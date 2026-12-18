"""Evaluate validated JD experience against candidate evidence supplied for this job."""

from typing import Literal

from pydantic import Field, NonNegativeInt

from .extraction_engine import ExtractionRun
from .extraction_transport import StrictModel
from .semantic_validation import DegreeExperienceRule, ExperienceRule

Result = Literal["met", "below_minimum", "unknown", "review"]


class CandidateExperience(StrictModel):
    overall_months: NonNegativeInt | None = None
    role_months: dict[str, NonNegativeInt] = Field(default_factory=dict)
    domain_months: dict[str, NonNegativeInt] = Field(default_factory=dict)
    skill_months: dict[str, NonNegativeInt] = Field(default_factory=dict)
    degrees: list[str] = Field(default_factory=list)
    # Month counts confirmed relevant to the requirement at this JD offset.
    related_months_by_offset: dict[int, NonNegativeInt] = Field(default_factory=dict)


def _key(text: str) -> str:
    return " ".join(text.casefold().replace("’", "'").split())


def _check_months(months: int | None, rule: ExperienceRule) -> Result:
    if months is None:
        return "unknown"
    if rule.minimum_months is not None and months < rule.minimum_months:
        return "below_minimum"
    if rule.maximum_months is not None and months > rule.maximum_months:
        return "review"
    return "met"


def check_experience(rule: ExperienceRule, candidate: CandidateExperience) -> Result:
    if rule.scope == "overall":
        return _check_months(candidate.overall_months, rule)

    supplied = getattr(candidate, f"{rule.scope}_months")
    by_subject = {_key(subject): months for subject, months in supplied.items()}
    results = [_check_months(by_subject.get(_key(subject)), rule) for subject in rule.subjects]
    if not results:
        return "review"
    if len(results) == 1:
        return results[0]
    if rule.relation == "any_of":
        if "met" in results:
            return "met"
        if "review" in results:
            return "review"
        return "unknown" if "unknown" in results else "below_minimum"
    if rule.relation == "all_of":
        if "below_minimum" in results:
            return "below_minimum"
        if "review" in results:
            return "review"
        return "unknown" if "unknown" in results else "met"
    return "review"


def check_degree_experience(rule: DegreeExperienceRule, candidate: CandidateExperience) -> Result:
    degrees = {_key(degree) for degree in candidate.degrees}
    months = candidate.related_months_by_offset.get(rule.evidence.start_pos)
    eligible = [
        path.minimum_months for path in rule.any_of
        if path.degree and _key(path.degree) in degrees and path.minimum_months is not None
    ]
    if months is not None and any(months >= minimum for minimum in eligible):
        return "met"
    if any(path.requires_review for path in rule.any_of):
        return "review"
    if not eligible or months is None:
        return "unknown"
    return "below_minimum"


def evaluate_experience(run: ExtractionRun, candidate: CandidateExperience) -> dict:
    """Report one outcome per validated experience requirement with its JD evidence."""
    checks = [
        {
            "result": check_experience(finding.experience_rule, candidate),
            "level": finding.original.level,
            "rule": finding.experience_rule.model_dump(),
            "evidence": finding.evidence.model_dump(),
        }
        for request in run.accepted for finding in request.semantic_findings
        if finding.experience_rule is not None
    ]
    checks.extend(
        {"result": check_degree_experience(rule, candidate), **rule.model_dump()}
        for rule in run.degree_experience
    )
    return {"structurally_complete": run.structurally_complete, "experience_checks": checks}
