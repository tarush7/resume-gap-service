"""Replay the three failed requests from Ascend's first healthcare JD benchmark.

From the repo root, run python -m benchmarks.replay_healthcare_extraction.
Use --dry-run to verify the fixture and request plan without calling Ollama.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from career_intelligence.contracts import SourceDocument
from career_intelligence.document_processing import process_document
from career_intelligence.extraction_engine import Sender, make_ollama_sender
from career_intelligence.extraction_planner import (
    PlannerConfig,
    estimate_tokens,
    plan_extraction,
)
from career_intelligence.extraction_transport import (
    INSTRUCTIONS,
    ExperienceGroup,
    FactGroup,
    GroupedExtractionResult,
    StrictModel,
    prepare_requests,
    render_compact_source,
)
from career_intelligence.response_protocol import parse_complete_response
from career_intelligence.source_index import SourceIndex, build_source_index

JOB_ID = "3f715658-d2db-4b3f-a596-2dd1b56d7900"
JD_SHA256 = "57859a9fb13ee2788dd07590470cff8b717683374c83a63c16882b4317a2d227"
MODEL = "qwen3.5:9b"
BASELINE_BLOCK_COUNTS = [17, 13, 2, 25, 28]
BASELINE_ACCEPTED_BATCHES = [3, 5]
TARGET_LINE = (
    "3-5 years of relevant experience in healthcare billing, revenue cycle "
    "management, EHR/PMS, healthcare IT, or healthcare software."
)
TARGET_DURATION = re.compile(r"\b3\s*(?:-|–|—|to)\s*5\s+years?\b", re.IGNORECASE)

FACT_PROMPT = """Extract job facts from the indexed source blocks.
Each fact kind must be skill, role, responsibility, education, certification,
or other. Use responsibility for duties and skill for named capabilities.
Extract skills and responsibilities independently, even from the same block.
Use required, preferred, or unspecified for level. Do not infer mandatory
skills from duties. Use any_of for alternatives, all_of for explicit joint
requirements, and unspecified otherwise. Group names by source, kind, level,
and relation. Leave candidate duration to the experience pass. Ignore headings
alone and company background. Refer to the supplied source IDs.
Return one JSON object with only facts. No Markdown or prose."""

EXPERIENCE_PROMPT = """Extract only explicitly quantified candidate experience.
Use scope domain for an industry or business area, skill for a named skill,
role for time in a role, overall for total candidate experience, and
unspecified when the scope is unclear. Copy each duration with its units.
Preserve a duration and its alternative subjects together in one group using
any_of. Use all_of for explicit joint requirements and unspecified otherwise.
Use required, preferred, or unspecified for level. Ignore company age.
Refer to the supplied source IDs. Use an empty list if there is no candidate
duration. Return one JSON object with only experience. No Markdown or prose."""


class FactsResult(StrictModel):
    facts: list[FactGroup]


class ExperienceResult(StrictModel):
    experience: list[ExperienceGroup]


@dataclass(frozen=True)
class ReplayRequest:
    batch: int
    label: str
    index: SourceIndex
    schema: type[StrictModel]
    instructions: str

    def payload(self, config: PlannerConfig) -> dict:
        schema = self.schema.model_json_schema()
        source = render_compact_source(self.index)
        messages = [
            {"role": "system", "content": self.instructions},
            {"role": "user", "content": (
                "SCHEMA:\n" + json.dumps(schema, separators=(",", ":"))
                + "\nSOURCE BLOCKS:\n" + source
            )},
        ]
        input_tokens = estimate_tokens(json.dumps(messages, ensure_ascii=False))
        if (estimate_tokens(source) > config.batch_budget
                or input_tokens + config.output_reserve
                + config.safety_reserve > config.context_tokens):
            raise ValueError(f"Batch {self.batch}, {self.label} exceeds the request budget")
        return {
            "model": MODEL, "messages": messages, "format": schema,
            "stream": False, "think": False, "keep_alive": "5m",
            "options": {
                "temperature": 0, "seed": 42, "num_ctx": config.context_tokens,
                "num_predict": config.output_reserve,
            },
        }


def prepare_replay(document: SourceDocument, config: PlannerConfig) -> list[ReplayRequest]:
    originals = [
        request
        for batch in plan_extraction(document, config)
        for request in prepare_requests(build_source_index(document, batch), config)
    ]
    if [len(request.index.blocks) for request in originals] != BASELINE_BLOCK_COUNTS:
        raise ValueError("The current request plan does not match the five baseline requests")

    first, second, _, fourth, _ = (request.index for request in originals)
    middle = len(second.blocks) // 2
    left = SourceIndex(second.batch_id, second.blocks[:middle])
    right = SourceIndex(second.batch_id, second.blocks[middle:])
    return [
        ReplayRequest(1, "facts", first, FactsResult, FACT_PROMPT),
        ReplayRequest(1, "experience", first, ExperienceResult, EXPERIENCE_PROMPT),
        ReplayRequest(2, "first-half", left, GroupedExtractionResult, INSTRUCTIONS),
        ReplayRequest(2, "second-half", right, GroupedExtractionResult, INSTRUCTIONS),
        ReplayRequest(4, "facts", fourth, FactsResult, FACT_PROMPT),
        ReplayRequest(4, "experience", fourth, ExperienceResult, EXPERIENCE_PROMPT),
    ]


def run_attempt(document: SourceDocument, request: ReplayRequest, payload: dict,
                send: Sender) -> dict:
    attempt = {
        "batch": request.batch, "pass": request.label,
        "batch_id": request.index.batch_id,
        "source_ids": [block.source_id for block in request.index.blocks],
    }
    start = time.perf_counter()
    raw = None
    try:
        response = send(payload)
        attempt.update(
            input_tokens=response.get("prompt_eval_count"),
            output_tokens=response.get("eval_count"),
            done_reason=response.get("done_reason"),
        )
        if response.get("done") is not True:
            raise ValueError("Ollama did not report completion")
        raw = response["message"]["content"]
        if not isinstance(raw, str):
            raise ValueError("Response content must be text")
        result = parse_complete_response(raw, attempt["done_reason"], request.schema)
        grounded = {}
        for field, items in result.model_dump().items():
            grounded[field] = []
            for item in items:
                evidence = request.index.resolve(item["source_id"])
                document.validate_evidence(evidence)
                grounded[field].append({**item, "evidence": evidence.model_dump()})
        attempt.update(status="accepted", result=grounded)
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        attempt.update(status="failed", error=str(exc))
        if isinstance(raw, str):
            attempt["response_text"] = raw
    attempt["seconds"] = round(time.perf_counter() - start, 2)
    return attempt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    jobs = json.loads(args.jobs.read_text(encoding="utf-8"))["jobs"]
    job = next((record for record in jobs if str(record["id"]) == JOB_ID), None)
    if job is None:
        parser.error(f"The healthcare benchmark JD {JOB_ID} is missing")
    text = job["job_description"]
    if hashlib.sha256(text.encode()).hexdigest() != JD_SHA256:
        parser.error("The healthcare JD text differs from the baseline fixture")

    document = process_document(JOB_ID, "job_description", text)
    config = PlannerConfig()
    requests = prepare_replay(document, config)
    payloads = [request.payload(config) for request in requests]
    report = {"job_title": job["job_title"], "model": MODEL}
    if args.dry_run:
        report["planned_requests"] = [
            {"batch": request.batch, "pass": request.label,
             "source_ids": [block.source_id for block in request.index.blocks]}
            for request in requests
        ]
        print(json.dumps(report, indent=2))
        return 0

    if not os.environ.get("OLLAMA_URL"):
        parser.error("Set OLLAMA_URL to your Ollama server URL")
    send = make_ollama_sender(os.environ["OLLAMA_URL"])
    attempts = []
    start = time.perf_counter()
    for request, payload in zip(requests, payloads):
        print(f"Batch {request.batch}, {request.label} → Ollama", file=sys.stderr)
        attempt = run_attempt(document, request, payload, send)
        attempts.append(attempt)
        print(f"  {attempt['status']} in {attempt['seconds']:.2f}s", file=sys.stderr)

    failed_batches = sorted({a["batch"] for a in attempts if a["status"] == "failed"})
    recovered = sorted({a["batch"] for a in attempts} - set(failed_batches))
    matches = [
        group
        for attempt in attempts
        for group in attempt.get("result", {}).get("experience", [])
        if TARGET_LINE in group["evidence"]["quote"]
        and TARGET_DURATION.search(group["duration"])
    ]
    report["summary"] = {
        "baseline_accepted_batches": BASELINE_ACCEPTED_BATCHES,
        "recovered_batches": recovered,
        "unresolved_batches": failed_batches,
        "structurally_complete_with_baseline": not failed_batches,
        "target_experience_found": bool(matches),
        "target_experience_matches": matches,
        "requests_made": len(attempts),
        "input_tokens": sum(a.get("input_tokens") or 0 for a in attempts),
        "output_tokens": sum(a.get("output_tokens") or 0 for a in attempts),
        "replay_wall_seconds": round(time.perf_counter() - start, 2),
    }
    report["attempts"] = attempts
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(failed_batches or not matches))


if __name__ == "__main__":
    raise SystemExit(main())
