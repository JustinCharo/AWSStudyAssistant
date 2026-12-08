# GET /progress/{document_id}
import os

import boto3
from boto3.dynamodb.conditions import Key

from common import respond

results = boto3.resource("dynamodb").Table(os.environ["RESULTS_TABLE"])


def lambda_handler(event, context):
    doc_id = (event.get("pathParameters") or {}).get("document_id")
    if not doc_id:
        return respond(400, {"error": "missing document_id"})
    try:
        items = results.query(KeyConditionExpression=Key("document_id").eq(doc_id))["Items"]
    except Exception as e:
        return respond(500, {"error": str(e)})
    avg = round(sum(float(i["score"]) for i in items) / len(items), 2) if items else None
    return respond(200, {"document_id": doc_id, "answered": len(items), "average_score": avg, "results": items})
