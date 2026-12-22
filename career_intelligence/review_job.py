"""Compare a saved job and résumé and render a local advisory review."""

import argparse
from collections.abc import Callable
from datetime import date
import json
import os
from pathlib import Path
import sys

import httpx

from .compare_resume_experience import compare_resume_experience
from .contracts import ResumeIntelligence
from .document_processing import process_document
from .embedding_cache import CachedEmbedder, Embed, ollama_embedder
from .extraction_engine import Sender, make_ollama_sender
from .job_extraction_cache import extract_job_cached
from .job_review import render_report
from .resume_retrieval import MODEL as EMBEDDING_MODEL, retrieve
from .retrieval_context import resume_blocks
from .semantic_review import needs_duration_review, review, review_targets


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _get_job(path: Path, job_id: str) -> dict:
    records = json.loads(path.read_text(encoding="utf-8"))["jobs"]
    jobs = [job for job in records if str(job["id"]) == job_id]
    if len(jobs) != 1:
        raise ValueError(f"Expected one saved job with ID {job_id} in {path}, found {len(jobs)}")
    job = jobs[0]
    jd = job.get("job_description")
    if not isinstance(jd, str) or not jd.strip():
        raise ValueError(f"Job {job_id} has no description")
    return job


def run_job_review(
    resume: ResumeIntelligence, job: dict, *, output_dir: Path, cache_dir: Path,
    backend: str, as_of: date, send: Sender, make_embed: Callable[[], Embed],
) -> dict:
    """Run the existing extraction, retrieval, review and HTML stages in order."""
    document = process_document(str(job["id"]), "job_description", job["job_description"])
    output_dir.mkdir(mode=0o700)
    print(f"Saving run to {output_dir}", file=sys.stderr, flush=True)
    print("1/3 Comparing the saved job and résumé", file=sys.stderr, flush=True)
    extraction, cached = extract_job_cached(
        document, send, cache_dir=cache_dir / "job-extraction", backend=backend.rstrip("/"),
    )
    comparison = compare_resume_experience(extraction, resume, as_of=as_of)
    _write_json(output_dir / "comparison.json", comparison)
    print(f"JD extraction cache: {'hit' if cached else 'miss'}", file=sys.stderr, flush=True)
    if not extraction.structurally_complete:
        raise ValueError(f"JD extraction is incomplete. See {output_dir / 'comparison.json'}")

    print("2/3 Retrieving evidence for open qualitative checks", file=sys.stderr, flush=True)
    targets = review_targets(comparison, document.text)
    queries = list(dict.fromkeys(
        row["requirement"] for row in targets if not needs_duration_review(row)
    ))
    if queries:
        embed = make_embed()
        retrieval = retrieve(resume, queries, embed)
        retrieval["embedding_model"] = EMBEDDING_MODEL
        if isinstance(embed, CachedEmbedder):
            retrieval["embedding_cache"] = {"hits": embed.hits, "misses": embed.misses}
    else:
        # The review stage still records deferred duration checks without embeddings.
        retrieval = {
            "resume_version": resume.resume_version,
            "blocks_indexed": len(resume_blocks(resume)),
            "top_k": 5,
            "queries": [],
        }
    _write_json(output_dir / "retrieval.json", retrieval)

    print("3/3 Reviewing citations and rendering the HTML report", file=sys.stderr, flush=True)
    report = review(resume, comparison, document.text, retrieval, send)
    _write_json(output_dir / "review.json", report)
    title = " · ".join(
        str(job[key]) for key in ("company", "job_title") if job.get(key)
    ) or "Job review"
    (output_dir / "job-review.html").write_text(render_report(report, title), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resume", type=Path, help="Previously extracted ResumeIntelligence JSON")
    parser.add_argument("job_id", help="Job ID in the jobs dataset")
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--output-dir", type=Path, required=True, help="New output directory")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--cache-dir", type=Path, default=(
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ascend"
    ))
    args = parser.parse_args()
    backend = os.environ.get("OLLAMA_URL")
    if not backend:
        parser.error("Set OLLAMA_URL to the approved Ollama server")
    try:
        resume = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
        job = _get_job(args.jobs, args.job_id)
        with httpx.Client(timeout=120) as client:
            report = run_job_review(
                resume, job, output_dir=args.output_dir, cache_dir=args.cache_dir, backend=backend,
                as_of=args.as_of, send=make_ollama_sender(backend),
                make_embed=lambda: ollama_embedder(
                    client, backend, EMBEDDING_MODEL, args.cache_dir / "embeddings",
                ),
            )
    except FileExistsError:
        parser.error(f"Output directory already exists: {args.output_dir}")
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Job review stopped: {error}")
    print(f"Report: {args.output_dir / 'job-review.html'}")
    print("Statuses:", report["status_counts"])
    print("Verdicts:", report["proposed_outcomes"])
    print("Unresolved:", report["unresolved_request_ids"])
    return int(bool(report["unresolved_request_ids"]))


if __name__ == "__main__":
    raise SystemExit(main())
