# StudyBot: one-command AWS setup

Sets up the whole app (PDF processing, question generation, API Gateway, DynamoDB, grading) in
**one** AWS account, in **us-east-2**, plus a browser frontend in `frontend/`.

```
Browser -> POST /uploadpdf -> studybot-upload: PDF to S3, pypdf text by page, Bedrock questions,
                              check each cited passage is on its page, save questions
Browser -> POST /answer    -> studybot-post-answer -> Bedrock grading -> saves result
Browser -> GET /questions/{id}, GET /progress/{id} -> read the tables
```

## Before you start

1. **Turn on the model.** Open the Bedrock console in us-east-2, try `nvidia.nemotron-nano-3-30b`
   in the chat playground, and request access under Model access if it asks.
2. **Set a budget alert.** Billing > Budgets > Create budget > $5 monthly, with your email.

## Run it (easiest: AWS CloudShell, no keys needed)

1. Sign in to the AWS console, switch the region to **US East (Ohio) us-east-2**, and open
   **CloudShell** (the `>_` icon at the top).
2. **Actions > Upload file** and upload `studybot-aws.zip`.
3. Run:
   ```bash
   unzip studybot-aws.zip && cd studybot-aws
   python3 deploy.py
   ```
   If it says `No module named boto3`, run `pip3 install --user boto3` and try again.
   (deploy.py pip-installs `pypdf` into `build/` and bundles it into the upload Lambda.)
4. It prints your API base URL (also saved to `api_url.txt`).

## Run the frontend

1. Paste the API base URL into `frontend/js/config.js` (`API_BASE_URL`).
2. Serve the folder from your own computer (ES modules don't load from `file://`):
   ```bash
   cd frontend && python3 -m http.server 8080
   ```
3. Open http://localhost:8080, keep dev tools open, upload a PDF, answer, submit.

Running it from your own computer also works: `pip install boto3`, run `aws configure` with an
IAM user's access keys (never your root keys), then the same command.

## Test it

A 4-page sample PDF (`sample_notes.pdf`, networking lecture notes) is included. From the
`studybot-aws` folder:
```bash
bash run_test.sh
```
It uploads the PDF, lists the questions, answers the first one with a deliberately partial answer
(so you can see partial credit), and shows progress, printing how long each call took. The upload
response includes a `generation` block (citations verified, pages corrected, questions dropped,
seconds). If the upload fails, it prints the recent upload Lambda logs.

To test your own PDF (under 4 MB, ideally about 10 pages), upload it to CloudShell and run
`bash run_test.sh ~/your_notes.pdf`.

## Change code

Edit a file in `lambdas/`, then run `deploy.py` again with the same arguments. It updates existing
resources instead of creating duplicates.

## Frontend contract

| Method | Path | Request body | Response |
|---|---|---|---|
| POST | `/uploadpdf` | `{"pdf_base64": "..."}` | `{document_id, questions:[{question_id, question, concept, page, citation_verified}], generation:{...}}` |
| GET | `/questions/{document_id}` | none | `{document_id, questions:[...]}` |
| POST | `/answer` | `{document_id, question_id, student_answer}` | `{question_id, score, max_score, feedback, missed_concepts, recommendation}` |
| GET | `/progress/{document_id}` | none | `{document_id, answered, average_score, results:[...]}` |

Correct answers and source quotes are never sent to the browser.

## If something fails

- **Upload returns 504, or "question generation failed: Read timeout":** generation took longer
  than API Gateway's 29-second limit. Use a shorter PDF (the model reads at most ~30,000
  characters of it), or lower `MAX_PROMPT_CHARS` in `lambdas/upload.py`.
- **"grading failed: ... AccessDenied" or "model identifier is invalid":** the model isn't
  enabled, or isn't available in us-east-2. Fix it in the Bedrock console, or redeploy with
  `--model-id <other model id>`.
- **"on-demand throughput isn't supported":** redeploy with `--model-id` set to the model's
  inference profile ID (the one with a `us.` prefix, under Cross-region inference).
- **Anything else:** CloudWatch > Log groups > `/aws/lambda/studybot-<name>`.

## Delete everything

```bash
python3 teardown.py
```
This removes the API, the Lambdas, both tables (and all their data), the PDF bucket, and the IAM role.
