# Ascend Intelligence Service

AI-powered career intelligence platform.

## Overview

Ascend transforms unstructured job descriptions and resumes into structured, reusable career intelligence.

## Core Objectives

- Structured job description and resume extraction.
- Centralized skill registry and alias resolution.
- Deterministic experience calculations.
- LLM-assisted job scoring and tiering.
- Market skill demand and career gap analytics.
- Model-independent analysis prompt generation.

## Technology Stack

- Python
- FastAPI
- PostgreSQL
- Nhost
- Ollama
- n8n

## Development Status

HLD v1.1 finalized. Implementation in progress.

The career intelligence pilot is available through Python modules. Its semantic review output remains separate from scoring. No live database setup is needed for the portable tests.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m benchmarks.benchmark_resume_review
```

The benchmark defaults to scripted vectors and responses. Private historical tests skip when the verification directory is absent. See [office validation](ASCEND_GPU_VALIDATION_GUIDE.md), [test results](ASCEND_TEST_REPORT.md), [sprint ledger](ASCEND_AUTONOMOUS_DEVELOPMENT_LOG.md) and [handoff](ASCEND_NEXT_SESSION_CONTEXT.md). SQL under sql/pilot is for an isolated evaluation database only.

### Read a saved job review

Render the semantic-review JSON as a local HTML file, then open it in a browser.

```bash
python -m career_intelligence.job_review review.json --output job-review.html --title "Job review"
```

The report shows advisory verdicts, the original JD text, and the cited résumé passages. It works offline and contains private résumé excerpts.

### Review another saved job

With `OLLAMA_URL` set to your approved Ollama server, use the same extracted résumé
and a job ID from the saved jobs dataset.

```bash
python -m career_intelligence.review_job extracted-resume.json JOB_ID \
  --jobs submission/data/jobs.json --output-dir new-job-review
```

The command reuses cached JD extractions and embeddings when available. It saves the
comparison, retrieval, review JSON and a standalone HTML report in the new directory.
