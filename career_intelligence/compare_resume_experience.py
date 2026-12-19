"""Compare an extracted resume with a saved job description."""

import argparse
from datetime import date
import json
import os
import sys
from pathlib import Path

from pydantic import ValidationError

from .capability_fit import evaluate_capabilities
from .contracts import ResumeIntelligence
from .document_processing import process_document
from .experience_fit import evaluate_experience
from .extraction_engine import ExtractionRun, make_ollama_sender
from .fit_score import score_fit
from .job_extraction_cache import CacheMissError, extract_job_cached
from .resume_timeline import calculate_resume_timeline
from .skill_fit import evaluate_skills, remove_experience_duplicates


def compare_resume_experience(
    run: ExtractionRun, resume: ResumeIntelligence, *, as_of: date,
) -> dict:
    timeline = calculate_resume_timeline(resume, as_of=as_of)
    report = {
        "job_id": run.document_id,
        "resume_version": resume.resume_version,
        "as_of": as_of.isoformat(),
        "candidate_experience": timeline.candidate.model_dump(),
        "dated_employment_months": timeline.dated_employment_months,
        "unresolved_activity_ids": list(timeline.unresolved_activity_ids),
        "unresolved_request_ids": list(run.unresolved_request_ids),
        "skill_checks": evaluate_skills(run, resume),
        "capability_checks": evaluate_capabilities(run, resume),
        **evaluate_experience(run, timeline.candidate),
    }
    report["skill_checks"] = remove_experience_duplicates(
        report["skill_checks"], report["experience_checks"],
    )
    report["fit_score"] = score_fit(report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resume", type=Path, help="Path to a ResumeIntelligence JSON file")
    parser.add_argument("job_id", help="Job ID in the jobs dataset")
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument(
        "--jd-cache-dir", type=Path,
        default=Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        / "ascend" / "job-extraction",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cache-only", action="store_true", help="Fail on a miss without sending a request")
    mode.add_argument("--refresh-jd", action="store_true", help="Re-extract the JD with Ollama")
    args = parser.parse_args()

    try:
        resume = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
    except (OSError, ValidationError) as error:
        parser.error(f"Cannot load extracted resume {args.resume}: {error}")

    try:
        records = json.loads(args.jobs.read_text(encoding="utf-8"))["jobs"]
        job = next((record for record in records if str(record["id"]) == args.job_id), None)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Cannot load jobs dataset {args.jobs}: {error}")
    if job is None:
        parser.error(f"Job {args.job_id} is missing from {args.jobs}")
    if not isinstance(job.get("job_description"), str) or not job["job_description"].strip():
        parser.error(f"Job {args.job_id} has no description")

    server_url = os.environ.get("OLLAMA_URL")
    if not server_url:
        parser.error("Set OLLAMA_URL to your Ollama server URL")

    document = process_document(args.job_id, "job_description", job["job_description"])
    try:
        run, cache_hit = extract_job_cached(
            document, None if args.cache_only else make_ollama_sender(server_url),
            cache_dir=args.jd_cache_dir, backend=server_url.rstrip("/"), refresh=args.refresh_jd,
        )
    except CacheMissError:
        parser.error("JD cache miss. No request sent. Check the backend, input and extraction version.")
    print(f"JD extraction cache: {'hit' if cache_hit else 'miss'}", file=sys.stderr)
    report = compare_resume_experience(run, resume, as_of=args.as_of)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if run.structurally_complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
