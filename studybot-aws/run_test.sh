#!/usr/bin/env bash
# Usage: bash run_test.sh [pdf]
set -u
cd "$(dirname "$0")"

PDF="${1:-sample_notes.pdf}"
REGION="us-east-2"

if [ ! -f api_url.txt ]; then
  echo "api_url.txt not found. Run deploy.py first:"
  echo "  python3 deploy.py"
  exit 1
fi
if [ ! -f "$PDF" ]; then
  echo "PDF not found: $PDF"
  exit 1
fi

echo "=== StudyBot end-to-end test ==="
echo "API: $(cat api_url.txt)"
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
