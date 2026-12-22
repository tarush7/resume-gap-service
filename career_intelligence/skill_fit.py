"""Compare evidence-backed resume skills with extracted JD skill groups."""

import re

from .contracts import ResumeIntelligence
from .extraction_engine import ExtractionRun

SKILLS_VERSION = "resume_timeline_skills_v1"
ALIASES = {"postgres": "postgresql", "structured query language": "sql"}
ILLUSTRATIVE_LIST = re.compile(
    r"\b(?:such as|for example|(?:tools?|platforms?|technologies|frameworks?|"
    r"languages?|skills?)\s+like)\b|\b(?:e\.g\.|etc\.)(?=\W|$)",
    re.IGNORECASE,
)
DURATION_AS_SKILL = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:[-–—]\s*\d+(?:\.\d+)?|\+)?"
    r"\s*(?:years?|months?))(?:\s+of)?\s+(?:relevant\s+)?experience",
    re.IGNORECASE,
)
COUNT_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
MINIMUM_OPTIONS = re.compile(
    r"\bat\s+least\s+(?P<count>[0-9]{1,3}|" + "|".join(COUNT_WORDS)
    + r")\s*(?::\s*|\bof\b\s*(?:(?:the following|these(?: skills)?)\b\s*)?:?\s*)",
    re.IGNORECASE,
)
OPTION_SEPARATOR = re.compile(r"\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+", re.I)


def skill_key(name: str) -> str:
    key = " ".join(name.casefold().split())
    return ALIASES.get(key, key)


def skill_mentioned(name: str, quote: str) -> bool:
    key = skill_key(name)
    if not key:
        return False
    names = {key, *(alias for alias, canonical in ALIASES.items() if canonical == key)}
    text = " ".join(quote.casefold().split())
    return any(re.search(rf"(?<![\w+#]){re.escape(term)}(?![\w+#])", text) for term in names)


def preserve_minimum_options(check: dict) -> dict:
    """Apply an explicit option count only to a verified complete skill list."""
    quote = check.get("job_evidence", {}).get("quote", "")
    matches = list(MINIMUM_OPTIONS.finditer(quote))
    if not matches:
        return check

    match = matches[0]
    raw_count = match["count"].lower()
    minimum = int(raw_count) if raw_count.isdecimal() else COUNT_WORDS[raw_count]
    names = [skill_key(item["name"]) for item in check["skills"]]
    options = [skill_key(name) for name in OPTION_SEPARATOR.split(quote[match.end():].strip().rstrip("."))]
    result = {**check, "relation": "any_of", "minimum_required": minimum}
    if (
        len(matches) != 1 or "" in options or len(set(options)) != len(options)
        or sorted(names) != sorted(options) or not 1 <= minimum <= len(options)
        or check.get("reason") == "illustrative_skill_list"
    ):
        return {**result, "result": "review",
                "reason": check.get("reason") or "unverified_minimum_options"}

    outcomes = [item["result"] for item in check["skills"]]
    met = outcomes.count("met")
    if met >= minimum:
        status = "met"
    elif len(outcomes) - outcomes.count("not_evidenced") < minimum:
        status = "not_evidenced"
    elif "review" in outcomes:
        status = "review"
    else:
        status = "unknown"
    result.update(result=status, option_count=len(options))
    return result


def _evidence_key(evidence: dict) -> tuple:
    return evidence["document_id"], evidence["start_pos"], evidence["end_pos"]


def remove_experience_duplicates(skill_checks: list[dict], experience_checks: list[dict]) -> list[dict]:
    """Remove role and duration labels already represented by a validated rule."""
    covered_roles = {}
    for check in experience_checks:
        rule = check.get("rule")
        if rule and rule["scope"] == "role":
            key = _evidence_key(check["evidence"])
            covered_roles.setdefault(key, set()).update(skill_key(name) for name in rule["subjects"])
    if not covered_roles:
        return skill_checks

    kept = []
    for check in skill_checks:
        roles = covered_roles.get(_evidence_key(check["job_evidence"]))
        if roles is None:
            kept.append(check)
            continue
        items = [
            item for item in check["skills"]
            if skill_key(item["name"]) not in roles
            and not DURATION_AS_SKILL.fullmatch(item["name"].strip())
        ]
        if not items:
            continue
        if len(items) == len(check["skills"]):
            kept.append(check)
            continue
        outcomes = {item["result"] for item in items}
        if check["relation"] != "all_of" or check.get("reason") == "illustrative_skill_list":
            result = "review"
        elif "review" in outcomes:
            result = "review"
        elif "unknown" in outcomes:
            result = "unknown"
        elif "not_evidenced" in outcomes:
            result = "not_evidenced"
        else:
            result = "met"
        kept.append(preserve_minimum_options({**check, "skills": items, "result": result}))
    return kept


def evaluate_skills(run: ExtractionRun, resume: ResumeIntelligence) -> list[dict]:
    """Return a check per JD skill group, preserving level and alternatives."""
    coverage_complete = resume.extraction_version == SKILLS_VERSION
    candidate = {}
    for skill in resume.skills:
        quotes = [
            evidence.model_dump() for evidence in skill.evidence
            if skill_mentioned(skill.name, evidence.quote)
        ]
        if quotes:
            candidate.setdefault(skill_key(skill.name), []).extend(quotes)

    checks = []
    for request in run.accepted:
        for group in request.result.facts:
            if group.kind != "skill":
                continue
            evidence = request.resolve(group.source_id)
            items = []
            for name in group.names:
                resume_evidence = candidate.get(skill_key(name), [])
                if not skill_mentioned(name, evidence.quote):
                    result = "review"
                elif resume_evidence:
                    result = "met"
                else:
                    result = "not_evidenced" if coverage_complete else "unknown"
                items.append({"name": name, "result": result, "resume_evidence": resume_evidence})
            outcomes = {item["result"] for item in items}
            illustrative = len(items) > 1 and ILLUSTRATIVE_LIST.search(evidence.quote) is not None
            if illustrative:
                status = "review"
            elif outcomes == {"met"} or (group.relation == "any_of" and "met" in outcomes):
                status = "met"
            elif "review" in outcomes or (len(items) > 1 and group.relation == "unspecified"):
                status = "review"
            elif "unknown" in outcomes:
                status = "unknown"
            else:
                status = "not_evidenced"
            checks.append(preserve_minimum_options({
                "level": group.level, "relation": group.relation, "result": status,
                **({"reason": "illustrative_skill_list"} if illustrative else {}),
                "skills": items, "job_evidence": evidence.model_dump(),
            }))
    return checks
