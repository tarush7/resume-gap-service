"""Open a semantic review as a standalone, read-only HTML report."""

import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
from string import Template


OUTCOMES = {
    "demonstrated": "Demonstrated",
    "partial": "Partial evidence",
    "not_evidenced": "No evidence found",
    "review": "Needs interpretation",
    "unknown": "Unknown",
    "deferred_duration": "Duration deferred",
    "planned": "Planned",
    "unresolved": "Unresolved",
}


def _check_outcome(row: dict) -> str:
    status = row["status"]
    if status == "accepted":
        verdict = row["result"]
        return verdict if verdict in OUTCOMES else "unresolved"
    return status if status in ("deferred_duration", "planned") else "unresolved"


def _passage(source_id: str, source: dict) -> str:
    evidence = source["evidence"]
    return (
        f'<div class="passage"><span class="source-id">{escape(source_id)}</span>'
        f'<blockquote>{escape(evidence["quote"])}</blockquote></div>'
    )


def _card(row: dict, outcome: str) -> str:
    status = row["status"]
    label = OUTCOMES[outcome]
    explanation = row.get("explanation") or {
        "deferred_duration": "Experience duration is evaluated separately.",
        "planned": "This check was planned in a dry run.",
        "unresolved": f"Processing status: {status.replace('_', ' ')}.",
    }.get(outcome, "Open this check to inspect the cited evidence.")
    sources = row.get("sources", {})
    cited = row.get("cited_ids", []) if status == "accepted" else []
    citations = "".join(_passage(key, sources[key]) for key in cited)
    uncited = [(key, source) for key, source in sources.items() if key not in cited]
    additional = ""
    if uncited:
        passages = "".join(_passage(key, source) for key, source in uncited)
        additional = (
            f'<details class="additional"><summary>Other retrieved passages ({len(uncited)})</summary>'
            f"{passages}</details>"
        )
    if not citations:
        citations = '<p class="muted">No citations recorded for this check.</p>'
    check_id = escape(row["id"])
    requirement = escape(row["requirement"])
    quote = escape(row["job_evidence"]["quote"])
    return f"""
      <details class="check" data-outcome="{outcome}">
        <summary>
          <span class="check-id">{check_id}</span>
          <span class="check-title">{requirement}</span>
          <span class="badge {outcome}">{label}</span>
        </summary>
        <div class="check-body">
          <p class="explanation">{escape(explanation)}</p>
          <div class="evidence-grid">
            <section><h3>Original job description</h3><blockquote>{quote}</blockquote></section>
            <section><h3>Cited résumé evidence</h3>{citations}{additional}</section>
          </div>
        </div>
      </details>"""


def render_report(report: dict, title: str = "Job review") -> str:
    """Render semantic-review JSON without modifying or re-evaluating any verdicts."""
    rows = report["reviews"]
    if not isinstance(rows, list):
        raise ValueError("Expected a reviews list in the semantic-review report")
    counts = Counter(_check_outcome(row) for row in rows)
    stats = "".join(
        f'<div><dt>{label}</dt><dd>{counts[outcome]}</dd></div>'
        for outcome, label in OUTCOMES.items() if counts[outcome]
    )
    filters = "".join(
        f'<option value="{outcome}">{label} ({counts[outcome]})</option>'
        for outcome, label in OUTCOMES.items() if counts[outcome]
    )
    cards = "".join(_card(row, _check_outcome(row)) for row in rows)
    template = Path(__file__).with_name("job_review.html").read_text(encoding="utf-8")
    return Template(template).substitute(
        title=escape(title),
        job_id=escape(str(report.get("job_id") or "—")),
        resume_version=escape(str(report.get("resume_version") or "—")),
        prompt_version=escape(str(report.get("prompt_version") or "—")),
        stats=stats,
        filters=filters,
        cards=cards,
        total=len(rows),
        empty_hidden="hidden" if rows else "",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="Saved semantic-review JSON")
    parser.add_argument("--output", type=Path, required=True, help="New HTML report path")
    parser.add_argument("--title", default="Job review")
    args = parser.parse_args()
    try:
        report = json.loads(args.review.read_text(encoding="utf-8"))
        rendered = render_report(report, args.title)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(rendered)
    except FileExistsError:
        parser.error(f"Output already exists: {args.output}. Choose a new filename.")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(f"Could not render the semantic-review report: {error}")
    print(args.output)


if __name__ == "__main__":
    main()
