import json
import pytest

from career_intelligence.contracts import ResumeSkill, SourceEvidence
from career_intelligence.market_snapshot import snapshot
from test_retrieval_context import resume


def market_data():
    jobs, reports = [], []
    for i, title, text, names in [
        (1,"Technical Manager","SQL. Structured Query Language and product lifecycle.",
         ["SQL"] * 10 + ["Structured Query Language","product lifecycle"]),
        (2,"APM","SQL and Mixpanel",["SQL","Mixpanel"]),
        (3,"APM","Leadership",[]),
        (4,"APM","SQL",["SQL"]),
        (5,"APM","SQL",["SQL"]),
    ]:
        key = f"00000000-0000-0000-0000-{i:012d}"
        jobs.append(dict(id=key, job_title=title, job_description=text,
                         posted_at=f"2026-01-0{i}T12:00:00Z",source="linkedin" if i == 1 else "indeed"))
        e = dict(document_id=key, quote=text, start_pos=0, end_pos=len(text))
        if i < 5:
            reports.append(dict(job_id=key, structurally_complete=i != 4, skill_checks=[
                dict(job_evidence=e, relation="all_of",level="required",
                     skills=[dict(name=n) for n in names])] if names else []))
    r = resume("Used SQL.")
    e = SourceEvidence(document_id="v1", chunk_id=r.document.chunks[0].chunk_id,
                       quote="Used SQL.", start_pos=0, end_pos=9)
    r.skills.append(ResumeSkill(name="SQL", evidence=[e], activity_ids=[]))
    return jobs, reports, r


def test_unprocessed_and_skills():
    payload = snapshot(*market_data())
    assert [j["state"] for j in payload["jobs"]] == ["complete"]*3 + ["incomplete","unprocessed"]
    assert len(payload["jobs"][0]["mentions"]) == 3
    assert not payload["jobs"][3]["mentions"]
    assert payload["resumes"][0]["mentions"][0]["alias"] == "sql"
    assert 'job_description' not in json.dumps(payload)


def test_duration_and_ungrounded():
    jobs, reports, r = market_data()
    g = reports[0]["skill_checks"][0]
    g["skills"] = [dict(name="Java"), dict(name="6+ years of experience as APM")]
    out = snapshot(jobs, reports)
    assert not out["jobs"][0]["mentions"] and out["jobs"][0]["rejected"] == 2
    g["job_evidence"]["end_pos"] -= 1
    with pytest.raises(ValueError):
        snapshot(jobs, reports)


def test_duplicate_and_unknown_jobs():
    jobs, reports, r = market_data()
    with pytest.raises(ValueError):
        snapshot(jobs, reports * 2)
    with pytest.raises(ValueError):
        snapshot(jobs[1:], reports)
    with pytest.raises(ValueError):
        snapshot(jobs * 2, reports)


@pytest.mark.parametrize("quote,name,keep", [
    ("3 years using SQL", "SQL", True),
    ("1–2 years of experience as an APM", "APM", False),
    ("2 years as a Product Owner", "Product Owner", False),
])
def test_role_or_skill(quote, name, keep):
    jobs, reports, _ = market_data()
    jobs[0]["job_description"] = quote
    g = reports[0]["skill_checks"][0]
    g["job_evidence"].update(quote=quote, end_pos=len(quote))
    g["skills"] = [dict(name=name)]
    assert bool(snapshot(jobs, reports)["jobs"][0]["mentions"]) is keep
