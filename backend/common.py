# Helpers shared by every Lambda. deploy.py bundles this file next to each handler.
import json
from decimal import Decimal

HEADERS = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
# never sent to the browser
HIDDEN_FIELDS = ("correct_answer", "source_quote")


def to_json(value):
    # DynamoDB returns numbers as Decimal
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def respond(code, body):
    return {"statusCode": code, "headers": HEADERS, "body": json.dumps(body, default=to_json)}
