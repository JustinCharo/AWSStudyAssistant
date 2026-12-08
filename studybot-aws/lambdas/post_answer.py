# POST /answer {document_id, question_id, student_answer}
import json
import os
import re
import time
from decimal import Decimal

import boto3

ddb = boto3.resource("dynamodb")
bedrock = boto3.client("bedrock-runtime")
questions = ddb.Table(os.environ["QUESTIONS_TABLE"])
results = ddb.Table(os.environ["RESULTS_TABLE"])
HEADERS = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}

PROMPT = """You are grading a student's short answer.

Question: {question}
Correct answer: {correct_answer}
Concept: {concept}
Student answer: {student_answer}

Score the student answer from 0 to 10 (integer) based on how completely and accurately
it matches the correct answer. Respond with ONLY this JSON and nothing else:
{{"score": <0-10>, "feedback": "<1-2 sentences>", "missed_concepts": ["<concept>", ...], "recommendation": "<1 sentence on what to review>"}}"""


def to_json(value):
    # DynamoDB returns numbers as Decimal
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def respond(code, body):
    return {"statusCode": code, "headers": HEADERS, "body": json.dumps(body, default=to_json)}


def extract_json(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"no JSON in model output: {text[:300]}")
    return json.loads(match.group(0))


def lambda_handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
        doc_id = body["document_id"]
        q_id = body["question_id"]
        answer = body["student_answer"]
    except (KeyError, json.JSONDecodeError):
        return respond(400, {"error": "need document_id, question_id, student_answer"})

    q = questions.get_item(Key={"document_id": doc_id, "question_id": q_id}).get("Item")
    if not q:
        return respond(400, {"error": "question not found"})

    prompt = PROMPT.format(
        question=q.get("question", ""),
        correct_answer=q.get("correct_answer", ""),
        concept=q.get("concept", ""),
        student_answer=answer,
    )

    try:
        resp = bedrock.converse(
            modelId=os.environ["MODEL_ID"],
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 1500, "temperature": 0},
        )
        text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"])
        grade = extract_json(text)
        score = max(0, min(10, int(grade["score"])))
    except Exception as e:
        return respond(500, {"error": f"grading failed: {e}"})

    result = {
        "question_id": q_id,
        "score": score,
        "max_score": 10,
        "feedback": grade.get("feedback", ""),
        "missed_concepts": grade.get("missed_concepts", []),
        "recommendation": grade.get("recommendation", ""),
    }
    results.put_item(Item={
        **result,
        "document_id": doc_id,
        "student_id": "student001",
        "student_answer": answer,
        "concept": q.get("concept", ""),
        "page": q.get("page"),
        "timestamp": int(time.time()),
    })
    return respond(200, result)
