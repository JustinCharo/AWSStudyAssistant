# GET /questions/{document_id}
import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

table = boto3.resource("dynamodb").Table(os.environ["QUESTIONS_TABLE"])
HEADERS = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}


def to_json(value):
    # DynamoDB returns numbers as Decimal
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def respond(code, body):
    return {"statusCode": code, "headers": HEADERS, "body": json.dumps(body, default=to_json)}


def lambda_handler(event, context):
    doc_id = (event.get("pathParameters") or {}).get("document_id")
    if not doc_id:
        return respond(400, {"error": "missing document_id"})
    try:
        items = table.query(KeyConditionExpression=Key("document_id").eq(doc_id))["Items"]
    except Exception as e:
        return respond(500, {"error": str(e)})
    for q in items:
        q.pop("correct_answer", None)
        q.pop("source_quote", None)
    return respond(200, {"document_id": doc_id, "questions": items})
