#!/usr/bin/env python3
# Deletes everything deploy.py created. Usage: python3 teardown.py [--yes]
import sys

import boto3
from botocore.exceptions import ClientError

from deploy import (API_NAME, FUNCTIONS, QUESTIONS_TABLE, REGION, RESULTS_TABLE,
                    ROLE_NAME, PREFIX, bucket_name)

session = boto3.Session(region_name=REGION)


def quiet(fn, **kwargs):
    try:
        fn(**kwargs)
        return True
    except ClientError:
        return False


def main():
    bucket = bucket_name(session.client("sts").get_caller_identity()["Account"])
    if "--yes" not in sys.argv:
        ok = input(f"Delete {API_NAME}, {len(FUNCTIONS)} Lambdas, tables {QUESTIONS_TABLE} and "
                   f"{RESULTS_TABLE} (ALL DATA), bucket {bucket} (ALL PDFs), and role {ROLE_NAME}? "
                   "Type 'delete': ")
        if ok.strip() != "delete":
            sys.exit("Cancelled.")

    apigw = session.client("apigateway")
    for page in apigw.get_paginator("get_rest_apis").paginate():
        for api in page["items"]:
            if api["name"] == API_NAME:
                apigw.delete_rest_api(restApiId=api["id"])
                print(f"deleted api {api['id']}")

    lam = session.client("lambda")
    for name in FUNCTIONS:
        if quiet(lam.delete_function, FunctionName=name):
            print(f"deleted lambda {name}")

    ddb = session.client("dynamodb")
    for t in (QUESTIONS_TABLE, RESULTS_TABLE):
        if quiet(ddb.delete_table, TableName=t):
            print(f"deleted table {t}")

    s3 = session.resource("s3").Bucket(bucket)
    try:
        s3.objects.all().delete()
        s3.delete()
        print(f"deleted bucket {bucket}")
    except ClientError:
        pass

    iam = session.client("iam")
    quiet(iam.delete_role_policy, RoleName=ROLE_NAME, PolicyName=f"{PREFIX}-access")
    quiet(iam.detach_role_policy, RoleName=ROLE_NAME,
          PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    if quiet(iam.delete_role, RoleName=ROLE_NAME):
        print(f"deleted role {ROLE_NAME}")
    print("Done.")


if __name__ == "__main__":
    main()
