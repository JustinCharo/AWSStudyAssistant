# AWSStudyAssistant


An AI study assistant built on AWS that I previously built on my school github where a user uploads a PDF of course notes, answer generated questions, and get graded feedback.

## Run the demo (backend already deployed)
1. `cd frontend`
2. `python3 -m http.server 8080`
3. Open http://localhost:8080

## Deploy your own backend
See [infra/README.md](infra/README.md) (run `infra/deploy.py` from AWS CloudShell in us-east-2).

## Project structure
- `backend/`: Lambda functions, plus `common.py` with helpers they share
- `infra/`: deploy and teardown scripts, and the full setup guide
- `frontend/`: browser UI; reads the API URL from `config.json`, which `infra/deploy.py` writes
- `tests/`: end-to-end API test and a sample PDF

## Planned improvements
Now that the project is on my personal GitHub, I plan to keep working on it. Ideas include:
- Cleaning up the structure and merging the two frontends into one
- Making the backend configurable through environment variables instead of hard-coded URLs
- Better error handling and support for larger PDFs
- Tests and CI
- Improving the UI and feedback quality

