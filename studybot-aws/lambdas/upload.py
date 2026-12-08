# POST /uploadpdf {pdf_base64}: store PDF, extract pages, generate and check questions
import base64
import io
import json
import os
import re
import time
import uuid
from decimal import Decimal

import boto3
from botocore.config import Config
from pypdf import PdfReader

table = boto3.resource("dynamodb").Table(os.environ["QUESTIONS_TABLE"])
s3 = boto3.client("s3")
# API Gateway times out at 29s
bedrock = boto3.client("bedrock-runtime",
                       config=Config(read_timeout=24, connect_timeout=3, retries={"max_attempts": 1}))

HEADERS = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
NUM_QUESTIONS = 5
MIN_QUESTIONS = 3
MAX_PROMPT_CHARS = 30000
HIDDEN_FIELDS = ("correct_answer", "source_quote")

SYSTEM = ("You are an AI study assistant that writes short-answer practice questions from course "
          "notes. Output valid JSON only, with no markdown, code fences or text outside the JSON.")

PROMPT = """Write exactly {n} short-answer practice questions from the course notes below.
Cover different concepts, and prefer the most important ones. Each question must be answerable
from a single page.

Return ONLY this JSON:
{{"questions": [{{"question": "...", "correct_answer": "<1-3 sentences>", "concept": "<2-5 word concept name>",
  "page": <page number>, "source_quote": "<8-25 words copied EXACTLY from that page>"}}]}}

Course notes (each page starts with [Page N]):
{notes}"""


def to_json(value):
    # DynamoDB returns numbers as Decimal
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def respond(code, body):
    return {"statusCode": code, "headers": HEADERS, "body": json.dumps(body, default=to_json)}


def extract_pages(pdf_bytes):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = []
    for n, page in enumerate(reader.pages, start=1):
        text = re.sub(r"\s+", " ", page.extract_text() or "").strip()
        if text:
            pages.append({"page": n, "text": text})
    return pages


def notes_for_prompt(pages):
    per_page = max(500, MAX_PROMPT_CHARS // len(pages))
    return "\n\n".join(f"[Page {p['page']}] {p['text'][:per_page]}" for p in pages)


def model_text(resp):
    text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"])
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)


def extract_json(text):
    # try each {...} from the end, skipping reasoning text
    decoder = json.JSONDecoder()
    starts = [m.start() for m in re.finditer(r"\{", text)]
    for start in reversed(starts):
        try:
            obj, _ = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("questions"), list):
            return obj
    raise ValueError(f"no questions JSON in model output: {text[:300]}")


def generate_questions(pages):
    resp = bedrock.converse(
        modelId=os.environ["MODEL_ID"],
        system=[{"text": SYSTEM}],
        messages=[{"role": "user", "content": [{"text": PROMPT.format(
            n=NUM_QUESTIONS, notes=notes_for_prompt(pages))}]}],
        inferenceConfig={"maxTokens": 4000, "temperature": 0.3},
    )
    return extract_json(model_text(resp))["questions"]


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def locate_quote(quote, pages, claimed_page):
    # exact match first, then 80% word overlap; claimed page checked first
    q_words = words(quote)
    if len(q_words) < 4:
        return None
    ordered = sorted(pages, key=lambda p: p["page"] != claimed_page)
    needle = " ".join(q_words)
    for p in ordered:
        if needle in " ".join(words(p["text"])):
            return p["page"]
    best_page, best_score = None, 0.0
    for p in ordered:
        page_words = set(words(p["text"]))
        score = sum(w in page_words for w in q_words) / len(q_words)
        if score > best_score:
            best_page, best_score = p["page"], score
    return best_page if best_score >= 0.8 else None


def to_int(value):
    try:
        return int(re.search(r"\d+", str(value)).group(0))
    except (AttributeError, ValueError):
        return None


def verify(raw_questions, pages):
    checked = []
    for raw in raw_questions:
        if not isinstance(raw, dict) or not raw.get("question") or not raw.get("correct_answer"):
            continue
        claimed = to_int(raw.get("page"))
        quote = str(raw.get("source_quote") or "")
        found = locate_quote(quote, pages, claimed)
        checked.append({
            "question": str(raw["question"]).strip(),
            "correct_answer": str(raw["correct_answer"]).strip(),
            "concept": str(raw.get("concept") or "General").strip(),
            "page": found if found is not None else claimed,
            "source_quote": quote,
            "citation_verified": found is not None,
            "page_corrected": found is not None and claimed is not None and found != claimed,
        })

    verified = [q for q in checked if q["citation_verified"]]
    if len(verified) >= MIN_QUESTIONS:
        kept = verified
    else:
        kept = verified + [q for q in checked if not q["citation_verified"]]
    kept = kept[:NUM_QUESTIONS]
    for i, q in enumerate(kept, start=1):
        q["question_id"] = f"q{i:03d}"

    stats = {
        "generated": len(raw_questions),
        "citations_verified": len(verified),
        "pages_corrected": sum(q["page_corrected"] for q in checked),
        "dropped": len(checked) - len(kept) + (len(raw_questions) - len(checked)),
    }
    return kept, stats


def lambda_handler(event, context):
    started = time.time()
    try:
        body = json.loads(event.get("body") or "{}")
        pdf = base64.b64decode(body["pdf_base64"], validate=True)
    except Exception:
        return respond(400, {"error": 'send JSON: {"pdf_base64": "<base64-encoded PDF>"}'})
    if not pdf.startswith(b"%PDF"):
        return respond(400, {"error": "the uploaded file is not a PDF"})

    doc_id = str(uuid.uuid4())
    try:
        pages = extract_pages(pdf)
    except Exception as e:
        return respond(400, {"error": f"could not read the PDF: {e}"})
    if not pages:
        return respond(400, {"error": "no selectable text found in the PDF (is it a scan?)"})
    try:
        s3.put_object(Bucket=os.environ["PDF_BUCKET"], Key=f"documents/{doc_id}.pdf",
                      Body=pdf, ContentType="application/pdf")
        questions, stats = verify(generate_questions(pages), pages)
    except Exception as e:
        return respond(500, {"error": f"question generation failed: {e}"})
    if not questions:
        return respond(500, {"error": "the model returned no usable questions; try again"})
    stats["pages"] = len(pages)

    # DynamoDB needs Decimal, not float
    items = json.loads(json.dumps(questions), parse_float=Decimal)
    with table.batch_writer() as batch:
        for q in items:
            batch.put_item(Item={**q, "document_id": doc_id})

    public = [{k: v for k, v in q.items() if k not in HIDDEN_FIELDS} for q in questions]
    stats["seconds"] = round(time.time() - started, 1)
    print(json.dumps({"document_id": doc_id, **stats}))
    return respond(200, {"document_id": doc_id, "questions": public, "generation": stats})
