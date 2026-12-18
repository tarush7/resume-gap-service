"""Compare Beep's four product deliverables with a saved resume."""

import argparse
import json
from pathlib import Path
import re

from .contracts import ResumeIntelligence, SourceEvidence

JOB_ID = "eff20a25-e159-45a9-b10d-3a97beeaf0f7"
JD_QUOTE = "- Create PRDs, user flows, wireframes, and feature requirements."
DELIVERABLES = (
    ("Create PRDs", r"\b(?:PRDs?|product requirements documents?)\b", ""),
    ("Create user flows", r"\b(?:user|UX) flows?\b", ""),
    ("Create wireframes", r"\bwireframes?\b", ""),
    ("Create feature requirements", r"\bfeature (?:requirements|specifications)\b",
     r"|\b(?:user stories|acceptance criteria|requirements)\b"),
)
NEGATED = re.compile(r"\b(?:no experience|lack(?:ed|ing)?|never|did not|didn't|without)\b", re.I)


def _check_deliverable(
    resume: ResumeIntelligence, start: int, deliverable: str, exact: str, related_pattern: str,
) -> dict:
    related_terms = re.compile(exact + related_pattern, re.I)
    verbs = "authored|wrote|defined|created|documented|drafted"
    if deliverable in ("Create user flows", "Create wireframes"):
        verbs += "|designed|mapped|built"
    authored = re.compile(
        rf"^\s*(?:[-*•]\s*)?(?:{verbs})\s+"
        rf"(?:(?:a|the|detailed|initial|interactive|low-fidelity|high-fidelity)\s+)*{exact}",
        re.I,
    )
    direct = []
    related = []
    for chunk in resume.document.chunks:
        offset = chunk.start_pos
        for line in chunk.text.splitlines(keepends=True):
            quote = line.strip()
            if related_terms.search(quote) and not NEGATED.search(quote):
                quote_start = offset + len(line) - len(line.lstrip())
                evidence = SourceEvidence(
                    document_id=chunk.document_id, chunk_id=chunk.chunk_id,
                    quote=quote, start_pos=quote_start, end_pos=quote_start + len(quote),
                )
                resume.document.validate_evidence(evidence)
                (direct if authored.search(quote) else related).append(evidence.model_dump())
            offset += len(line)

    if direct:
        result = "demonstrated"
        explanation = f"The resume explicitly supports the deliverable: {deliverable}."
    elif related:
        result = "partial"
        explanation = "The resume mentions related work or skills and leaves direct authorship unclear."
    else:
        result = "not_evidenced"
        explanation = "The pilot found no matching evidence for this deliverable."
    return {
        "deliverable": deliverable, "result": result, "explanation": explanation,
        "job_evidence": {"quote": JD_QUOTE, "start_pos": start, "end_pos": start + len(JD_QUOTE)},
        "direct_resume_evidence": direct, "related_resume_evidence": related,
    }


def check_beep_deliverables(resume: ResumeIntelligence, jd: str) -> dict:
    if jd.count(JD_QUOTE) != 1:
        raise ValueError("The pilot responsibility is missing or ambiguous in the saved JD.")
    start = jd.index(JD_QUOTE)
    return {
        "job_id": JOB_ID, "resume_version": resume.resume_version,
        "capability_checks": [_check_deliverable(resume, start, *entry) for entry in DELIVERABLES],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resume", type=Path, help="Extracted resume JSON")
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--comparison", type=Path, help="Add these checks to a saved comparison")
    args = parser.parse_args()
    resume = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
    records = json.loads(args.jobs.read_text(encoding="utf-8"))["jobs"]
    job = next((row for row in records if str(row["id"]) == JOB_ID), None)
    if job is None:
        parser.error("The Beep pilot job is missing from the saved jobs dataset.")
    pilot = check_beep_deliverables(resume, job["job_description"])
    if args.comparison is not None:
        comparison = json.loads(args.comparison.read_text(encoding="utf-8"))
        if (comparison.get("job_id"), comparison.get("resume_version")) != (
            pilot["job_id"], pilot["resume_version"],
        ):
            parser.error("The comparison must match the pilot job ID and resume version.")
        pilot = {**comparison, "capability_checks": pilot["capability_checks"]}
    print(json.dumps(pilot, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
