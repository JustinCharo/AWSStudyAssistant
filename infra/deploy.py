#!/usr/bin/env python3
# Creates or updates the StudyBot backend. Usage: python3 deploy.py [--model-id ID]
import argparse
import io
import json
import os
import subprocess
import sys
import time
import zipfile

import boto3
from botocore.exceptions import ClientError

REGION = "us-east-2"
PREFIX = "studybot"
MODEL_ID = "nvidia.nemotron-nano-3-30b"
STAGE = "prod"
RUNTIME = "python3.12"

QUESTIONS_TABLE = f"{PREFIX}-questions"
RESULTS_TABLE = f"{PREFIX}-results"
ROLE_NAME = f"{PREFIX}-lambda-role"
API_NAME = f"{PREFIX}-api"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "backend")
BUILD = os.path.join(ROOT, "build")
FRONTEND_CONFIG = os.path.join(ROOT, "frontend", "config.json")
SHARED = ["common.py"]  # bundled into every Lambda

# name -> (file, timeout, memory, pip packages)
FUNCTIONS = {
    f"{PREFIX}-upload":        ("upload.py",        30, 1024, ["pypdf==5.*"]),
    f"{PREFIX}-get-questions": ("get_questions.py", 10, 128,  []),
    f"{PREFIX}-post-answer":   ("post_answer.py",   60, 512,  []),
    f"{PREFIX}-get-progress":  ("get_progress.py",  10, 128,  []),
}

ROUTES = [
    ("POST", "/uploadpdf",                f"{PREFIX}-upload"),
    ("GET",  "/questions/{document_id}",  f"{PREFIX}-get-questions"),
    ("POST", "/answer",                   f"{PREFIX}-post-answer"),
    ("GET",  "/progress/{document_id}",   f"{PREFIX}-get-progress"),
]

session = boto3.Session(region_name=REGION)
ddb = session.client("dynamodb")
iam = session.client("iam")
lam = session.client("lambda")
apigw = session.client("apigateway")
sts = session.client("sts")


def log(msg):
    print(f"  {msg}", flush=True)


def code(err):
    return err.response["Error"]["Code"]


def bucket_name(account_id):
    return f"{PREFIX}-pdfs-{account_id}"


def ensure_bucket(name):
    s3 = session.client("s3")
    try:
        s3.head_bucket(Bucket=name)
        log(f"bucket {name}: exists")
        return
    except ClientError as e:
        if code(e) not in ("404", "NoSuchBucket", "NotFound"):
            raise
    s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True,
        "BlockPublicPolicy": True, "RestrictPublicBuckets": True,
    })
    log(f"bucket {name}: created")


def ensure_table(name):
    try:
        ddb.describe_table(TableName=name)
        log(f"table {name}: exists")
    except ClientError as e:
        if code(e) != "ResourceNotFoundException":
            raise
        ddb.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "document_id", "AttributeType": "S"},
                {"AttributeName": "question_id", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "document_id", "KeyType": "HASH"},
                {"AttributeName": "question_id", "KeyType": "RANGE"},
            ],
        )
        ddb.get_waiter("table_exists").wait(TableName=name)
        log(f"table {name}: created")
    return ddb.describe_table(TableName=name)["Table"]["TableArn"]


def ensure_role(account_id):
    trust = {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole",
        }],
    }
    created = False
    try:
        arn = iam.get_role(RoleName=ROLE_NAME)["Role"]["Arn"]
        log(f"role {ROLE_NAME}: exists")
    except ClientError as e:
        if code(e) != "NoSuchEntity":
            raise
        arn = iam.create_role(
            RoleName=ROLE_NAME,
            AssumeRolePolicyDocument=json.dumps(trust),
            Description="StudyBot Lambdas: logs, DynamoDB, Bedrock, S3",
        )["Role"]["Arn"]
        created = True
        log(f"role {ROLE_NAME}: created")

    iam.attach_role_policy(
        RoleName=ROLE_NAME,
        PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
    )
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query",
                           "dynamodb:UpdateItem", "dynamodb:BatchWriteItem"],
                "Resource": [f"arn:aws:dynamodb:{REGION}:{account_id}:table/{PREFIX}-*"],
            },
            {
                "Effect": "Allow",
                "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                "Resource": "*",
            },
            {
                "Effect": "Allow",
                "Action": ["s3:PutObject", "s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{bucket_name(account_id)}/*"],
            },
        ],
    }
    iam.put_role_policy(RoleName=ROLE_NAME, PolicyName=f"{PREFIX}-access",
                        PolicyDocument=json.dumps(policy))
    if created:
        log("waiting 10s for the new role to propagate...")
        time.sleep(10)
    return arn


def install_packages(packages):
    target = os.path.join(BUILD, "-".join(p.split("=")[0] for p in packages))
    if not os.path.isdir(target):
        log(f"installing {', '.join(packages)} for bundling...")
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--disable-pip-version-check",
                        "--target", target, *packages], check=True)
    return target


def zip_source(filename, packages):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(BACKEND, filename), "lambda_function.py")
        for shared in SHARED:
            z.write(os.path.join(BACKEND, shared), shared)
        if packages:
            root = install_packages(packages)
            for folder, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for name in files:
                    full = os.path.join(folder, name)
                    z.write(full, os.path.relpath(full, root))
    return buf.getvalue()


def wait_ready(name):
    try:
        lam.get_waiter("function_updated_v2").wait(FunctionName=name)
    except Exception:
        time.sleep(3)


def ensure_function(name, filename, timeout, memory, packages, role_arn, env):
    zipped = zip_source(filename, packages)
    config = dict(
        Role=role_arn,
        Handler="lambda_function.lambda_handler",
        Runtime=RUNTIME,
        Timeout=timeout,
        MemorySize=memory,
        Environment={"Variables": env},
    )
    try:
        lam.get_function(FunctionName=name)
        exists = True
    except ClientError as e:
        if code(e) != "ResourceNotFoundException":
            raise
        exists = False

    if exists:
        wait_ready(name)
        lam.update_function_code(FunctionName=name, ZipFile=zipped)
        wait_ready(name)
        lam.update_function_configuration(FunctionName=name, **config)
        wait_ready(name)
        log(f"lambda {name}: updated")
    else:
        # new roles take a few seconds to propagate
        for attempt in range(10):
            try:
                lam.create_function(FunctionName=name, Code={"ZipFile": zipped}, **config)
                break
            except ClientError as e:
                if code(e) == "InvalidParameterValueException" and attempt < 9:
                    time.sleep(3)
                    continue
                raise
        try:
            lam.get_waiter("function_active_v2").wait(FunctionName=name)
        except Exception:
            time.sleep(3)
        log(f"lambda {name}: created")
    return lam.get_function(FunctionName=name)["Configuration"]["FunctionArn"]


def ensure_api():
    for page in apigw.get_paginator("get_rest_apis").paginate():
        for api in page["items"]:
            if api["name"] == API_NAME:
                log(f"api {API_NAME}: exists ({api['id']})")
                return api["id"]
    api_id = apigw.create_rest_api(
        name=API_NAME,
        description="StudyBot backend",
        endpointConfiguration={"types": ["REGIONAL"]},
    )["id"]
    log(f"api {API_NAME}: created ({api_id})")
    return api_id


def all_resources(api_id):
    out = {}
    for page in apigw.get_paginator("get_resources").paginate(restApiId=api_id):
        for r in page["items"]:
            out[r["path"]] = r
    return out


def ensure_resource(api_id, path, resources):
    if path in resources:
        return resources[path]["id"]
    parent_path = path.rsplit("/", 1)[0] or "/"
    parent_id = ensure_resource(api_id, parent_path, resources)
    part = path.rsplit("/", 1)[1]
    r = apigw.create_resource(restApiId=api_id, parentId=parent_id, pathPart=part)
    resources[path] = r
    return r["id"]


def ignore_conflict(fn, **kwargs):
    try:
        return fn(**kwargs)
    except ClientError as e:
        if code(e) not in ("ConflictException",):
            raise


def ensure_method(api_id, resource_id, method, fn_arn):
    ignore_conflict(apigw.put_method, restApiId=api_id, resourceId=resource_id,
                    httpMethod=method, authorizationType="NONE")
    apigw.put_integration(
        restApiId=api_id, resourceId=resource_id, httpMethod=method,
        type="AWS_PROXY", integrationHttpMethod="POST",
        uri=f"arn:aws:apigateway:{REGION}:lambda:path/2015-03-31/functions/{fn_arn}/invocations",
    )


def ensure_cors(api_id, resource_id, methods):
    allow_methods = ",".join(sorted(set(methods) | {"OPTIONS"}))
    headers = {
        "method.response.header.Access-Control-Allow-Headers": "'Content-Type'",
        "method.response.header.Access-Control-Allow-Methods": f"'{allow_methods}'",
        "method.response.header.Access-Control-Allow-Origin": "'*'",
    }
    ignore_conflict(apigw.put_method, restApiId=api_id, resourceId=resource_id,
                    httpMethod="OPTIONS", authorizationType="NONE")
    apigw.put_integration(
        restApiId=api_id, resourceId=resource_id, httpMethod="OPTIONS",
        type="MOCK", requestTemplates={"application/json": '{"statusCode": 200}'},
    )
    ignore_conflict(apigw.put_method_response, restApiId=api_id, resourceId=resource_id,
                    httpMethod="OPTIONS", statusCode="200",
                    responseParameters={k: False for k in headers})
    apigw.put_integration_response(
        restApiId=api_id, resourceId=resource_id, httpMethod="OPTIONS",
        statusCode="200", responseParameters=headers,
        responseTemplates={"application/json": ""},
    )


def ensure_gateway_cors(api_id):
    # so gateway errors like 504 aren't reported as CORS errors
    for response_type in ("DEFAULT_4XX", "DEFAULT_5XX"):
        apigw.put_gateway_response(
            restApiId=api_id, responseType=response_type,
            responseParameters={
                "gatewayresponse.header.Access-Control-Allow-Origin": "'*'",
                "gatewayresponse.header.Access-Control-Allow-Headers": "'Content-Type'",
            },
        )


def allow_apigw_invoke(fn_name, api_id, account_id):
    try:
        lam.add_permission(
            FunctionName=fn_name,
            StatementId=f"apigw-{api_id}",
            Action="lambda:InvokeFunction",
            Principal="apigateway.amazonaws.com",
            SourceArn=f"arn:aws:execute-api:{REGION}:{account_id}:{api_id}/*",
        )
    except ClientError as e:
        if code(e) != "ResourceConflictException":
            raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-id", default=MODEL_ID, help=f"Bedrock model ID (default {MODEL_ID})")
    args = ap.parse_args()

    account_id = sts.get_caller_identity()["Account"]
    print(f"Deploying StudyBot to account {account_id}, region {REGION}")
    print("Question generation: in this account (S3 + pypdf + Bedrock)\n")

    print("[1/5] S3")
    ensure_bucket(bucket_name(account_id))

    print("[2/5] DynamoDB")
    ensure_table(QUESTIONS_TABLE)
    ensure_table(RESULTS_TABLE)

    print("[3/5] IAM")
    role_arn = ensure_role(account_id)

    print("[4/5] Lambda")
    env = {
        "QUESTIONS_TABLE": QUESTIONS_TABLE,
        "RESULTS_TABLE": RESULTS_TABLE,
        "MODEL_ID": args.model_id,
        "PDF_BUCKET": bucket_name(account_id),
    }
    fn_arns = {}
    for name, (src, timeout, memory, packages) in FUNCTIONS.items():
        fn_arns[name] = ensure_function(name, src, timeout, memory, packages, role_arn, env)

    print("[5/5] API Gateway")
    api_id = ensure_api()
    resources = all_resources(api_id)
    methods_by_path = {}
    for method, path, fn in ROUTES:
        rid = ensure_resource(api_id, path, resources)
        ensure_method(api_id, rid, method, fn_arns[fn])
        methods_by_path.setdefault(path, (rid, []))[1].append(method)
        log(f"route {method} {path} -> {fn}")
    for path, (rid, methods) in methods_by_path.items():
        ensure_cors(api_id, rid, methods)
    ensure_gateway_cors(api_id)
    for fn in {fn for _, _, fn in ROUTES}:
        allow_apigw_invoke(fn, api_id, account_id)
    apigw.create_deployment(restApiId=api_id, stageName=STAGE)
    log(f"deployed to stage '{STAGE}'")

    url = f"https://{api_id}.execute-api.{REGION}.amazonaws.com/{STAGE}"
    with open(FRONTEND_CONFIG, "w") as f:
        json.dump({"apiBaseUrl": url}, f, indent=2)
        f.write("\n")

    print(f"\nDone. API base URL:\n  {url}\n")
    for method, path, _ in ROUTES:
        print(f"  {method:4} {url}{path}")
    print("\nSaved to frontend/config.json (the frontend and tests read it). Next: bash tests/run_test.sh")


if __name__ == "__main__":
    main()
