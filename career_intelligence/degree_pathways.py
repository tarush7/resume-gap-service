"""Recognize fully specified degree and experience alternatives in a JD."""

from dataclasses import dataclass
import re

DEGREE = r"(?P<degree>bachelor['’]s degree|master['’]s degree|phd)"
DURATION = r"(?P<duration>(?P<amount>[1-9]\d{0,2})\s+(?P<unit>years?|months?))"
MINIMUM = r"(?:minimum of|at least)\s+"
FIRST = re.compile(
    rf"{MINIMUM}{DURATION}\s+of\s+"
    rf"(?P<experience>(?:(?:related|relevant|professional)\s+)?experience)"
    rf"\s+with\s+(?:a\s+)?{DEGREE}", re.I,
)
FORWARD = re.compile(
    rf"(?:{MINIMUM})?{DURATION}\s+(?:(?:of\s+)?experience\s+)?"
    rf"(?:and|with)\s+(?:a\s+)?{DEGREE}", re.I,
)
REVERSE = re.compile(
    rf"(?:a\s+)?{DEGREE}\s+with\s+(?:{MINIMUM})?{DURATION}\s+(?:of\s+)?experience",
    re.I,
)


@dataclass(frozen=True)
class DegreePathway:
    degree: str | None
    duration_text: str | None
    minimum_months: int | None
    source_clause: str
    requires_review: bool = False


def degree_pathways(quote: str) -> tuple[str, list[DegreePathway]] | None:
    """Require the complete source clause and at least two numeric alternatives."""
    line = re.sub(r"^[-*•]\s+", "", quote.strip()).removesuffix(".")
    first, *alternatives = re.split(r";\s+or\s+", line, flags=re.I)
    first_match = FIRST.fullmatch(first.strip())
    if first_match is None or not alternatives:
        return None

    def pathway(match: re.Match[str], clause: str) -> DegreePathway:
        multiplier = 12 if match["unit"].lower().startswith("year") else 1
        return DegreePathway(
            match["degree"], match["duration"], int(match["amount"]) * multiplier, clause,
        )

    results = [pathway(first_match, first.strip())]
    for alternative in alternatives:
        clause = alternative.strip()
        if clause.casefold() == "equivalent experience":
            results.append(DegreePathway(None, None, None, clause, requires_review=True))
            continue
        match = FORWARD.fullmatch(clause) or REVERSE.fullmatch(clause)
        if match is None:
            return None
        results.append(pathway(match, clause))
    return (
        (first_match["experience"], results)
        if sum(not branch.requires_review for branch in results) >= 2 else None
    )
