#!/usr/bin/env python3
# Usage: python3 test_api.py notes.pdf [--answer "..."]
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "config.json")


def call(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode(errors="replace")
    elapsed = time.time() - start
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = text
    print(f"\n{method} {url}  ->  {status}  ({elapsed:.1f}s)")
    print(json.dumps(parsed, indent=2) if not isinstance(parsed, str) else parsed)
    return status, parsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--url", help="API base URL (default: read frontend/config.json)")
    ap.add_argument("--answer", default="I am not sure, but I think it has to do with the main idea of the section.")
    args = ap.parse_args()

    url = args.url
    if not url:
        with open(CONFIG) as f:
            url = json.load(f)["apiBaseUrl"]
    url = url.rstrip("/")

    with open(args.pdf, "rb") as f:
        pdf_b64 = base64.b64encode(f.read()).decode()

    status, up = call("POST", f"{url}/uploadpdf", {"pdf_base64": pdf_b64})
    if status != 200:
        print("\nUpload failed; stopping. Check CloudWatch logs for studybot-upload.")
        sys.exit(1)
    doc_id = up["document_id"]
    first = up["questions"][0]

    call("GET", f"{url}/questions/{doc_id}")
    call("POST", f"{url}/answer", {
        "document_id": doc_id,
        "question_id": first["question_id"],
        "student_answer": args.answer,
    })
    call("GET", f"{url}/progress/{doc_id}")


if __name__ == "__main__":
    main()
