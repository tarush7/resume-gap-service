"""Match extracted job responsibilities against cited resume lines."""

import re

from .contracts import ResumeIntelligence, SourceEvidence
from .extraction_engine import ExtractionRun

ACTION_FORMS = {
    "analyze": "analyzed|analysed",
    "build": "built|developed|implemented",
    "create": "created|authored|wrote|drafted",
    "define": "defined",
    "design": "designed",
    "develop": "developed|built|implemented",
    "document": "documented",
    "implement": "implemented",
    "map": "mapped",
    "monitor": "monitored",
    "ship": "shipped|released",
    "test": "tested",
    "validate": "validated",
    "write": "wrote|authored|drafted",
}
OBJECT_ALIASES = {
    "specs": ("specifications",),
    "user flow": ("user flows", "ux flow", "ux flows"),
    "user flows": ("user flow", "ux flow", "ux flows"),
    "prds": ("prd", "product requirements documents", "product requirements document"),
    "wireframes": ("wireframe",),
    "llm extraction pipelines": ("llm extraction pipeline",),
}
NEGATION = re.compile(r"\b(?:no experience|never|did not|didn't|without|lack(?:ed|ing)?)\b", re.I)
COMPOUND = re.compile(r"[,;]|\b(?:and|or)\b", re.I)
ACTION = re.compile(r"^\s*(?:[-*•]\s*)?(\w+)\s+(.+?)\s*[.]?\s*$")
ARTICLE = re.compile(r"^(?:a|an|the)\s+", re.I)


def _phrase_pattern(phrases: tuple[str, ...]) -> str:
    escaped = (r"\s+".join(re.escape(word) for word in phrase.split()) for phrase in phrases)
    return r"(?<!\w)(?:" + "|".join(escaped) + r")(?!\w)"


def _resume_lines(resume: ResumeIntelligence) -> list[SourceEvidence]:
    lines = []
    for chunk in resume.document.chunks:
        offset = chunk.start_pos
        for line in chunk.text.splitlines(keepends=True):
            quote = line.strip()
            if quote and not NEGATION.search(quote):
                start = offset + len(line) - len(line.lstrip())
                lines.append(SourceEvidence(
                    document_id=chunk.document_id, chunk_id=chunk.chunk_id, quote=quote,
                    start_pos=start, end_pos=start + len(quote),
                ))
            offset += len(line)
    return lines


def _match(name: str, job_quote: str, lines: list[SourceEvidence]) -> tuple[str, str, list, list]:
    match = ACTION.fullmatch(name)
    if match is None or COMPOUND.search(match[2]):
        return "review", "The responsibility needs a specific action and deliverable.", [], []
    verb = match[1].casefold()
    deliverable = " ".join(ARTICLE.sub("", match[2]).casefold().split())
    actions = ACTION_FORMS.get(verb)
    if not actions or not deliverable:
        return "review", "The responsibility uses an action the matcher cannot assess.", [], []
    words = _phrase_pattern((deliverable, *OBJECT_ALIASES.get(deliverable, ())))
    job_pattern = rf"\b{re.escape(verb)}\s+(?:(?:a|an|the)\s+)?{words}"
    if not re.search(job_pattern, job_quote, re.I) or NEGATION.search(job_quote):
        return "review", "The extracted action and deliverable need verification in the JD quote.", [], []

    mention = re.compile(words, re.I)
    direct_pattern = re.compile(
        rf"^\s*(?:[-*•]\s*)?(?:{actions})\s+"
        rf"(?:(?:a|an|the|detailed|initial|interactive)\s+)*{words}",
        re.I,
    )
    direct, related = [], []
    for line in lines:
        if mention.search(line.quote):
            (direct if direct_pattern.search(line.quote) else related).append(line.model_dump())
    if direct:
        return "demonstrated", "The resume explicitly describes performing this action.", direct, related
    if related:
        return "partial", "The resume mentions the deliverable, with the candidate's action unclear.", direct, related
    return "not_evidenced", "The matcher found no resume quote for this deliverable.", direct, related


def evaluate_capabilities(run: ExtractionRun, resume: ResumeIntelligence) -> list[dict]:
    """Compare responsibilities with resume evidence without additional model calls."""
    lines = _resume_lines(resume)
    checks = []
    seen = set()
    for request in run.accepted:
        for group in request.result.facts:
            if group.kind != "responsibility":
                continue
            evidence = request.resolve(group.source_id)
            for name in group.names:
                key = (evidence.document_id, evidence.start_pos, evidence.end_pos,
                       " ".join(name.casefold().split()))
                if key in seen:
                    continue
                seen.add(key)
                result, explanation, direct, related = _match(name, evidence.quote, lines)
                checks.append({
                    "deliverable": name, "level": group.level, "relation": group.relation,
                    "result": result,
                    "explanation": explanation, "job_evidence": evidence.model_dump(),
                    "direct_resume_evidence": direct, "related_resume_evidence": related,
                })
    return checks
