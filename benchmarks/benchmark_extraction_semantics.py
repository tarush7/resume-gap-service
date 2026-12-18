"""Evaluate selected experience and role checks on three archived Ascend JDs.

Run from the repository root. The dry run checks the fixture and request plan
without contacting Ollama. The labeled expectations are used after extraction.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import sys
import time
from typing import Literal

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_engine import ExtractionRun, extract_job, make_ollama_sender
from career_intelligence.extraction_planner import plan_extraction
from career_intelligence.extraction_transport import ExperienceGroup, prepare_requests
from career_intelligence.semantic_validation import ExperienceRule
from career_intelligence.source_index import build_source_index

MODEL = "qwen3.5:9b"
CheckKind = Literal["duration", "collaboration", "conditional_duration"]


@dataclass(frozen=True)
class Check:
    kind: CheckKind
    quote: str
    rule: ExperienceRule | None = None


CASES = {
    "98490d37-7b74-4f1a-b551-a8567bad7c58": (
        Check(
            "duration",
            "- 6+ years of experience as a Product Owner, Business Analyst, or similar role.",
            ExperienceRule(
                scope="role", minimum_months=72, maximum_months=None,
                subjects=["Product Owner", "Business Analyst", "similar role"], relation="any_of",
            ),
        ),
        Check(
            "collaboration",
            "- Experience collaborating with cross-functional teams (engineering, QA, UX, marketing).",
        ),
    ),
    "f88eb3e3-d2f2-4e5c-890b-122cb6257a01": (
        Check(
            "duration",
            "- Candidate should have 10-13 years of total experience",
            ExperienceRule(
                scope="overall", minimum_months=120, maximum_months=156,
                subjects=[], relation="unspecified",
            ),
        ),
    ),
    "8d736216-3371-45df-a075-f04d1993a87a": (
        Check(
            "conditional_duration",
            "- Minimum of 8 years of related experience with a Bachelor’s degree; "
            "or 6 years and a Master’s degree; or a PhD with 3 years experience; "
            "or equivalent experience.",
        ),
    ),
}


def _rule_key(rule: ExperienceRule) -> tuple:
    subjects = tuple(sorted(" ".join(name.casefold().split()) for name in rule.subjects))
    return rule.scope, rule.minimum_months, rule.maximum_months, rule.relation, subjects


def evaluate_check(check: Check, document_text: str, run: ExtractionRun) -> dict:
    start = document_text.index(check.quote)
    end = start + len(check.quote)
    covered = False
    candidates = []
    for accepted in run.accepted:
        for block in accepted.request.index.blocks:
            if block.evidence.start_pos <= start and end <= block.evidence.end_pos:
                covered = True
        for finding in accepted.semantic_findings:
            source = finding.evidence
            if source.start_pos <= start and end <= source.end_pos:
                candidates.append(finding)

    if not covered:
        outcome = "source_not_accepted"
    elif check.kind == "collaboration":
        outcome = (
            "unsupported_role_accepted"
            if any(item.status == "validated_role" for item in candidates)
            else "pass"
        )
    else:
        rules = [item.experience_rule for item in candidates if item.experience_rule is not None]
        needs_review = any(
            item.status == "needs_review" and isinstance(item.original, ExperienceGroup)
            for item in candidates
        )
        if check.kind == "conditional_duration":
            if rules:
                outcome = "unsafe_numeric_rule"
            else:
                outcome = "pass" if needs_review else "missing"
        elif not rules:
            outcome = "needs_review" if needs_review else "missing"
        elif check.rule and all(_rule_key(rule) == _rule_key(check.rule) for rule in rules):
            outcome = "pass"
        else:
            outcome = "mismatch"

    return {
        "check": check.kind,
        "quote": check.quote,
        "start_pos": start,
        "end_pos": end,
        "outcome": outcome,
        "expected_rule": check.rule.model_dump() if check.rule else None,
        "findings": [item.model_dump() for item in candidates],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    records = json.loads(args.jobs.read_text(encoding="utf-8"))["jobs"]
    jobs = {str(record["id"]): record for record in records}
    prepared = []
    for job_id, checks in CASES.items():
        if job_id not in jobs:
            parser.error(f"Benchmark job {job_id} is missing")
        job = jobs[job_id]
        text = job["job_description"]
        if any(text.count(check.quote) != 1 for check in checks):
            parser.error(f"Benchmark evidence changed for {job['job_title']}")
        document = process_document(job_id, "job_description", text)
        requests = [
            request
            for batch in plan_extraction(document)
            for request in prepare_requests(build_source_index(document, batch))
        ]
        info = {
            "job_id": job_id, "title": job["job_title"], "source": job["source"],
            "word_count": len(text.split()), "planned_requests": len(requests),
        }
        prepared.append((document, checks, info))

    if args.dry_run:
        print(json.dumps({
            "model": MODEL,
            "jobs": [{**info, "checks": [check.kind for check in checks]}
                     for _, checks, info in prepared],
            "planned_requests": sum(info["planned_requests"] for _, _, info in prepared),
        }, indent=2))
        return 0

    if not os.environ.get("OLLAMA_URL"):
        parser.error("Set OLLAMA_URL to your Ollama server URL")
    send = make_ollama_sender(os.environ["OLLAMA_URL"])
    results = []
    started = time.perf_counter()
    for document, checks, info in prepared:
        print(f"Extracting {info['title']}", file=sys.stderr, flush=True)
        run = extract_job(document, send, model=MODEL)
        if run.initial_requests != info["planned_requests"]:
            raise ValueError("Live plan differs from the benchmark preflight plan")
        findings = [finding for request in run.accepted for finding in request.semantic_findings]
        results.append({
            **info,
            "structurally_complete": run.structurally_complete,
            "unresolved_request_ids": run.unresolved_request_ids,
            "actual_requests": len(run.attempts),
            "semantic_counts": dict(Counter(item.status for item in findings)),
            "checks": [evaluate_check(check, document.text, run) for check in checks],
            "attempts": [asdict(attempt) for attempt in run.attempts],
        })

    outcomes = Counter(check["outcome"] for result in results for check in result["checks"])
    complete = all(result["structurally_complete"] for result in results)
    passed = complete and set(outcomes) == {"pass"}
    print(json.dumps({
        "model": MODEL,
        "summary": {
            "jobs": len(results),
            "checks": sum(outcomes.values()),
            "outcomes": dict(outcomes),
            "structurally_complete_jobs": sum(result["structurally_complete"] for result in results),
            "planned_requests": sum(result["planned_requests"] for result in results),
            "actual_requests": sum(result["actual_requests"] for result in results),
            "seconds": round(time.perf_counter() - started, 2),
            "benchmark_passed": passed,
        },
        "jobs": results,
    }, indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
