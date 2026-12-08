#!/usr/bin/env bash
# Usage: bash tests/run_test.sh [pdf]
set -u
# resolve a PDF given on the command line before changing folders
if [ $# -ge 1 ]; then PDF="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; fi
cd "$(dirname "$0")"
PDF="${PDF:-sample_notes.pdf}"
REGION="us-east-2"

CONFIG="../frontend/config.json"
if [ ! -f "$CONFIG" ]; then
  echo "$CONFIG not found. Run deploy.py first:"
  echo "  python3 infra/deploy.py"
  exit 1
fi
if [ ! -f "$PDF" ]; then
  echo "PDF not found: $PDF"
  exit 1
fi

echo "=== StudyBot end-to-end test ==="
echo "API: $(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["apiBaseUrl"])' "$CONFIG")"
echo "PDF: $PDF"

# partial answer to show partial credit
if python3 test_api.py "$PDF" --answer "TCP makes sure data arrives, UDP does not."; then
  echo
  echo "=== All endpoints responded. Check the scores and feedback above. ==="
  exit 0
fi

# upload failed: show recent logs
echo
echo "=== Upload failed. Recent studybot-upload logs: ==="
aws logs tail /aws/lambda/studybot-upload --region "$REGION" --since 10m 2>/dev/null | tail -40
echo
echo "Common causes: Bedrock model not enabled in this account, generation took over ~25s"
echo "(try a shorter PDF), or the PDF has no selectable text."
exit 1
