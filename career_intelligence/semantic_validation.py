"""Check extracted JD experience and prior roles against their exact evidence."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Literal

from .contracts import SourceEvidence
from .degree_pathways import DegreePathway, degree_pathways
from .extraction_transport import (
    ExperienceGroup,
    FactGroup,
    GroupedExtractionResult,
    Relation,
    StrictModel,
)

Scope = Literal["overall", "domain", "role", "skill"]
Status = Literal["validated_duration", "qualitative", "validated_role", "needs_review"]

# Common single-unit quantities. Leave mixed units and complicated clauses
# for review so the scorer never uses a guess as an experience bound.
NUMBER = r"\d{1,3}(?:\.\d{1,2})?"
DURATION_TEXT = (
    r"(?P<bound>at least|minimum(?: of)?|up to|at most|no more than)?\s*"
    rf"(?P<first>{NUMBER})(?:\s*(?:[-–—]|\bto\b)\s*(?P<last>{NUMBER}))?"
    r"\s*(?P<plus>\+)?\s*(?P<unit>years?|yrs?|months?|mos?)\b"
)
DURATION = re.compile(r"(?<![\w.+/−-])" + DURATION_TEXT, re.IGNORECASE)
WRITTEN_DURATION = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    r"\s*(?:[-–—]|\bto\b)?\s*(?:years?|months?)\b",
    re.IGNORECASE,
)
EXPERIENCE_AFTER = re.compile(
    r"\s*['’]?\s*(?:of\s+)?"
    r"(?P<modifier>(?:(?:relevant|professional|work|total|overall|hands-on|"
    r"full-time|direct|practical|industry|working|prior)\s+)*)"
    r"experience\b(?P<tail>.*)",
    re.IGNORECASE | re.DOTALL,
)
PRIOR_ROLE = re.compile(r"\b(?:experience\s+(?:working\s+)?as|worked\s+as)\s+", re.I)
DOMAIN_CUE = re.compile(r"\b(?:healthcare|industry|sector|domain)\b", re.I)
UNCERTAIN_CLAUSE = re.compile(
    r"\b(?:not (?:required|necessary|essential|need)|no prior|in lieu of|"
    r"equivalent|substituted|waived|without prior|no experience|only if|"
    r"never|don['’]t need|doesn['’]t need|does not need)\b",
    re.IGNORECASE,
)
CANDIDATE_PREFIX = re.compile(
    r"(?:the\s+)?(?:candidates?|applicants?|you)\s+"
    r"(?:(?:(?:must|should|will)\s+)?have|has|(?:are|is)\s+expected\s+to\s+have|"
    r"need(?:s)?)|experience\s*:",
    re.IGNORECASE,
)


class ExperienceRule(StrictModel):
    scope: Scope
    minimum_months: int | None
    maximum_months: int | None
    subjects: list[str]
    relation: Relation


class SemanticFinding(StrictModel):
    status: Status
    reason: str
    original: FactGroup | ExperienceGroup
    evidence: SourceEvidence
    experience_rule: ExperienceRule | None = None


class DegreeExperienceRule(StrictModel):
    experience_text: str
    any_of: list[DegreePathway]
    evidence: SourceEvidence


def validate_degree_experience(evidence: SourceEvidence) -> DegreeExperienceRule | None:
    parsed = degree_pathways(evidence.quote)
    if parsed is None:
        return None
    experience_text, pathways = parsed
    return DegreeExperienceRule(experience_text=experience_text, any_of=pathways, evidence=evidence)


def _bounds(match: re.Match[str]) -> tuple[int | None, int | None] | None:
    multiplier = 12 if match["unit"].lower().startswith("y") else 1
    first = Decimal(match["first"]) * multiplier
    last = Decimal(match["last"]) * multiplier if match["last"] else None
    bound = (match["bound"] or "").lower()
    upper_only = bound in {"up to", "at most", "no more than"}
    if first != first.to_integral_value():
        return None
    if last is not None:
        if last != last.to_integral_value() or last < first or bound or match["plus"]:
            return None
        return int(first), int(last)
    if upper_only:
        return None if match["plus"] else (None, int(first))
    return int(first), None


def _subject_phrase(text: str) -> str:
    """Isolate a plain list before a trailing level or a secondary preference."""
    text = re.split(r",\s*(?:preferably|ideally)\b", text, maxsplit=1, flags=re.I)[0]
    text = re.sub(
        r"\s+(?:(?:is|are)\s+)?(?:required|preferred|mandatory)\.?\s*$",
        "",
        text,
        flags=re.I,
    )
    return text.strip().rstrip(".")


def _subject_key(text: str) -> str:
    return " ".join(text.casefold().split())


def _candidate_context(prefix: str) -> bool:
    prefix = prefix.strip().lstrip("-*•").strip()
    return not prefix or CANDIDATE_PREFIX.fullmatch(prefix) is not None


def _list_relation(phrase: str, subjects: list[str]) -> Relation | None:
    """Accept simple conjunctions and alternatives whose subjects all match."""
    phrase = re.sub(r"^(?:a|an)\s+", "", phrase.strip(), flags=re.I)
    connectors = set(re.findall(r"\b(?:and|or)\b", phrase.casefold()))
    if len(connectors) > 1 or re.search(r"[();]|\band/or\b", phrase, re.I):
        return None
    parts = [
        _subject_key(part)
        for part in re.split(r"\s*,\s*|\s+\b(?:and|or)\b\s+", phrase, flags=re.I)
    ]
    parts = [re.sub(r"^(?:and|or|a|an)\s+", "", part) for part in parts]
    expected = [_subject_key(subject) for subject in subjects]
    if not expected or Counter(parts) != Counter(expected):
        return None
    if len(parts) == 1:
        return "unspecified"
    if "or" in connectors:
        return "any_of"
    return "all_of" if "and" in connectors else None


def _experience_scope(
    modifier: str, tail: str, subjects: list[str],
) -> tuple[Scope, Relation] | None:
    phrase = _subject_phrase(tail)
    overall_label = (
        len(subjects) == 1
        and _subject_key(subjects[0]) in {"total experience", "overall experience"}
        and re.search(r"\b(?:overall|total)\b", modifier, re.I)
    )
    if not phrase and (not subjects or overall_label):
        return "overall", "unspecified"
    if re.search(r"\b(?:overall|total)\b", modifier, re.I):
        return None
    qualification = re.fullmatch(r"(as|in|using)\s+(.+)", phrase, flags=re.I)
    if qualification is None:
        return None
    connector, subject_phrase = qualification.groups()
    relation = _list_relation(subject_phrase, subjects)
    if relation is None:
        return None
    connector = connector.lower()
    if connector == "as":
        return "role", relation
    if connector == "using":
        return "skill", relation
    if DOMAIN_CUE.search(subject_phrase):
        return "domain", relation
    return None


def validate_experience(group: ExperienceGroup, evidence: SourceEvidence) -> SemanticFinding:
    match = DURATION.fullmatch(group.duration.strip())
    durations = list(DURATION.finditer(evidence.quote))
    original = {"original": group, "evidence": evidence}
    if (match is None and not durations and not re.search(r"\d", group.duration)
            and not WRITTEN_DURATION.search(evidence.quote)):
        return SemanticFinding(
            status="qualitative", reason="no_numeric_duration", **original,
        )
    if match is None or len(durations) != 1 or UNCERTAIN_CLAUSE.search(evidence.quote):
        return SemanticFinding(
            status="needs_review", reason="duration_not_unambiguously_supported", **original,
        )
    source_match = durations[0]
    bounds = _bounds(match)
    if bounds is None or bounds != _bounds(source_match):
        return SemanticFinding(
            status="needs_review", reason="duration_disagrees_with_evidence", **original,
        )
    # Require candidate context and keep qualifiers on wrapped lines.
    if not _candidate_context(evidence.quote[:source_match.start()]):
        return SemanticFinding(
            status="needs_review", reason="candidate_duration_context_unclear", **original,
        )
    clause = EXPERIENCE_AFTER.fullmatch(evidence.quote[source_match.end():])
    classification = (
        _experience_scope(clause["modifier"], clause["tail"], group.subjects) if clause else None
    )
    if classification is None:
        return SemanticFinding(
            status="needs_review", reason="scope_or_subjects_not_unambiguously_supported",
            **original,
        )
    scope, relation = classification
    return SemanticFinding(
        status="validated_duration",
        reason="confirmed" if (scope, relation) == (group.scope, group.relation)
        else "scope_or_relation_corrected",
        experience_rule=ExperienceRule(
            scope=scope, minimum_months=bounds[0], maximum_months=bounds[1],
            subjects=[] if scope == "overall" else group.subjects, relation=relation,
        ),
        **original,
    )


def validate_prior_role(group: FactGroup, evidence: SourceEvidence) -> SemanticFinding:
    matches = list(PRIOR_ROLE.finditer(evidence.quote))
    if (len(matches) == 1
            and _candidate_context(evidence.quote[:matches[0].start()])
            and not UNCERTAIN_CLAUSE.search(evidence.quote)):
        phrase = _subject_phrase(evidence.quote[matches[0].end():])
        relation = _list_relation(phrase, group.names)
        if relation is not None and (
            relation == group.relation or len(group.names) == 1
        ):
            return SemanticFinding(
                status="validated_role", reason="prior_role_supported",
                original=group, evidence=evidence,
            )
    return SemanticFinding(
        status="needs_review", reason="prior_role_not_unambiguously_supported",
        original=group, evidence=evidence,
    )


def validate_grouped_result(
    result: GroupedExtractionResult,
    resolve: Callable[[str], SourceEvidence],
) -> list[SemanticFinding]:
    """Check relevant items using an AcceptedRequest's result and resolve method."""
    return [
        validate_experience(group, resolve(group.source_id)) for group in result.experience
    ] + [
        validate_prior_role(group, resolve(group.source_id))
        for group in result.facts if group.kind == "role"
    ]


def audit_replay(report: dict, jobs: dict[str, str]) -> dict:
    """Validate the saved benchmark output against the original job text."""
    findings = []
    unresolved = []
    for attempt in report["attempts"]:
        if attempt["status"] != "accepted":
            unresolved.append({"batch": attempt["batch"], "pass": attempt["pass"]})
            continue
        evidence_by_id = {}
        items = {}
        for field, records in attempt["result"].items():
            items[field] = []
            for record in records:
                item = dict(record)
                evidence = SourceEvidence.model_validate(item.pop("evidence"))
                text = jobs[evidence.document_id]
                if text[evidence.start_pos:evidence.end_pos] != evidence.quote:
                    raise ValueError("Replay evidence does not match the original JD")
                source_id = item["source_id"]
                if source_id in evidence_by_id and evidence_by_id[source_id] != evidence:
                    raise ValueError("Conflicting replay evidence for the same source ID")
                evidence_by_id[source_id] = evidence
                items[field].append(item)
        result = GroupedExtractionResult.model_validate(
            {"facts": [], "experience": [], **items},
        )
        findings.extend(
            {"batch": attempt["batch"], "pass": attempt["pass"], **finding.model_dump()}
            for finding in validate_grouped_result(result, evidence_by_id.__getitem__)
        )
    return {
        "job_title": report["job_title"],
        "model": report["model"],
        "unresolved_attempts": unresolved,
        "counts": dict(Counter(finding["status"] for finding in findings)),
        "findings": findings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path, help="Saved replay JSON produced by the benchmark")
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    args = parser.parse_args()
    report = json.loads(args.replay.read_text(encoding="utf-8"))
    records = json.loads(args.jobs.read_text(encoding="utf-8"))["jobs"]
    jobs = {str(record["id"]): record["job_description"] for record in records}
    print(json.dumps(audit_replay(report, jobs), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
