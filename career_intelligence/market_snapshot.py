"""Prepare private skill observations from existing reports without inference or DB access."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from uuid import UUID

from .contracts import ResumeIntelligence
from .semantic_review import DURATION
import re
from .skill_fit import skill_mentioned


def _mention(name, level, relation, evidence):
    key = " ".join(name.casefold().split())
    if not key or DURATION.search(name) or not skill_mentioned(name, evidence["quote"]):
        return None
    return dict(alias=key, level=level, relation=relation, **{
        k: evidence[k] for k in ("quote", "start_pos", "end_pos")})


def snapshot(jobs: list[dict], comparisons: list[dict], resume: ResumeIntelligence | None = None):
    """One report per source job. Unknown aliases require explicit registry approval."""
    by_id = {str(UUID(c["job_id"])): c for c in comparisons}
    if len(by_id) != len(comparisons):
        raise ValueError("Supply only one comparison per job")
    records = []
    seen = set()
    for job in jobs:
        key = str(UUID(job["id"]))
        if key in seen:
            raise ValueError("Duplicate job ID")
        seen.add(key)
        posted = job.get("posted_at")
        if posted and datetime.fromisoformat(posted.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("Expected an offset-aware posting date")
        record = dict(job_id=key, source=job["source"], job_title=job["job_title"],
                      posted_at=posted, state="unprocessed", mentions=[], rejected=0)
        records.append(record)
        report = by_id.pop(key, None)
        if report is None:
            continue
        if report.get("structurally_complete") is not True or report.get("unresolved_request_ids"):
            record["state"] = "incomplete"
            continue
        record["state"] = "complete"
        text = job["job_description"]
        for group in report["skill_checks"]:
            e = group["job_evidence"]
            a, b = e["start_pos"], e["end_pos"]
            if (e["document_id"] != job["id"] or type(a) is not int or type(b) is not int
                    or not 0 <= a < b <= len(text) or text[a:b] != e["quote"]):
                raise ValueError("Job skill evidence mismatch")
            for item in group["skills"]:
                mention = _mention(item["name"], group["level"], group["relation"], e)
                if (mention is None or group.get("reason") == "illustrative_skill_list"
                        or (DURATION.search(e["quote"]) and
                                not re.search(r"\busing\s+" + re.escape(mention["alias"]) +
                                              r"(?![\w+#])", e["quote"], re.I))):
                    record["rejected"] += 1
                elif mention not in record["mentions"]:
                    record["mentions"].append(mention)
    if by_id:
        raise ValueError("Unknown job in comparison set")
    profiles = []
    if resume:
        mentions = []
        for skill in resume.skills:
            for evidence in skill.evidence:
                resume.document.validate_evidence(evidence)
                item = _mention(skill.name, "unspecified", "unspecified", evidence.model_dump())
                if item is not None and item not in mentions:
                    mentions.append(item)
        profiles.append(dict(resume_version=resume.resume_version, mentions=mentions,
                             extraction_version=resume.extraction_version))
    return {"format": "ascend_market_v1", "jobs": records, "resumes": profiles}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=Path, default=Path("submission/data/jobs.json"))
    parser.add_argument("--comparison", action="append", required=True, type=Path)
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    try:
        result = snapshot(json.loads(args.jobs.read_bytes())["jobs"],
                          [json.loads(p.read_bytes()) for p in args.comparison],
                          ResumeIntelligence.model_validate_json(args.resume.read_bytes())
                          if args.resume else None)
    except (ValueError, AttributeError, OSError, TypeError, KeyError) as exc:
        parser.error(f"Cannot verify market inputs ({type(exc).__name__})")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
