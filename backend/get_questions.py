# GET /questions/{document_id}
import os

import boto3
from boto3.dynamodb.conditions import Key

from common import HIDDEN_FIELDS, respond

table = boto3.resource("dynamodb").Table(os.environ["QUESTIONS_TABLE"])


def lambda_handler(event, context):
    doc_id = (event.get("pathParameters") or {}).get("document_id")
    if not doc_id:
        return respond(400, {"error": "missing document_id"})
    try:
        items = table.query(KeyConditionExpression=Key("document_id").eq(doc_id))["Items"]
    except Exception as e:
        return respond(500, {"error": str(e)})
    for q in items:
        for field in HIDDEN_FIELDS:
            q.pop(field, None)
    return respond(200, {"document_id": doc_id, "questions": items})
