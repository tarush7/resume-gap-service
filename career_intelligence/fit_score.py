"""Score the assessed requirements in an Ascend comparison report."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .skill_fit import preserve_minimum_options, remove_experience_duplicates

WEIGHTS = {"required": 2, "preferred": 1, "unspecified": 1}
ASSESSED = {"met", "not_evidenced", "below_minimum"}
PENDING = {"unknown", "review"}


def score_fit(report: dict) -> dict:
    weights = Counter()
    counts = Counter()
    required_gaps = []
    experience = report["experience_checks"]
    skills = [
        preserve_minimum_options(check)
        for check in remove_experience_duplicates(report["skill_checks"], experience)
    ]
    for field, checks in (("skill_checks", skills), ("experience_checks", experience)):
        for check in checks:
            result = check["result"]
            level = check.get("level") or "unspecified"
            if result not in ASSESSED | PENDING:
                raise ValueError(f"Unexpected comparison result: {result}")
            weights[result] += WEIGHTS[level]
            counts[result] += 1
            if level == "required" and result in {"not_evidenced", "below_minimum"}:
                evidence = check.get("job_evidence") or check["evidence"]
                required_gaps.append({"type": field, "result": result, "quote": evidence["quote"]})

    total = sum(weights.values())
    assessed = sum(weights[result] for result in ASSESSED)
    complete = report["structurally_complete"]
    return {
        "status": "incomplete" if not complete else ("scored" if assessed else "unassessed"),
        "assessed_fit_percent": round(100 * weights["met"] / assessed, 1)
        if complete and assessed else None,
        "coverage_percent": round(100 * assessed / total, 1) if total else None,
        "counts": dict(counts),
        "required_gaps": required_gaps,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    print(json.dumps(score_fit(report), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
