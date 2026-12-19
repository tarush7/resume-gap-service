import json
from datetime import date
from uuid import UUID

import pytest

from career_intelligence.compare_resume_experience import compare_resume_experience
from career_intelligence.document_processing import process_document
from career_intelligence.extract_resume import extract_resume, VERSION
from career_intelligence.job_extraction_cache import CacheMissError, extract_job_cached
from career_intelligence.market_snapshot import snapshot
from career_intelligence.resume_retrieval import retrieve
from career_intelligence.semantic_review import review
from test_retrieval_context import embed
from test_semantic_review import decision, reply

TEXT = "## Experience\n- Analyst at Example | Jan 2024 - Sep 2024\n- Created\n\n  UX flows.\n- Used SQL."
FIX = dict(source_id="S002", title="Analyst", activity_type="employment",
           organization="Example", start="Jan 2024", end="Sep 2024")


def response(data):
    return {"done": True, "done_reason": "stop", "message": {"content": json.dumps(data)}}


def initial():
    return response(dict(activities=[{"source_id": "S002"}],
                         skills=[{"name": "SQL", "source_id": "S005"}]))


def test_extraction_cache_to_review_and_market(tmp_path):
    calls = []
    def send(payload):
        calls.append(payload)
        if len(calls) == 1:
            return initial()
        assert set(json.loads(payload["messages"][1]["content"])) == {"S002"}
        return response(dict(activities=[FIX]))
    r = extract_resume(TEXT, "r", send)
    assert len(calls) == 2 and r.skills[0].name == "SQL"
    job_id = str(UUID(int=1))
    jd = "- Create user flows.\n- SQL"
    doc = process_document(job_id, "job_description", jd)
    def jd_send(payload):
        return response({"facts":[dict(source_id=key, kind=kind, names=[name],
                                       level="required", relation="unspecified")
            for key,kind,name in [("S001","responsibility","Create user flows"),
                                  ("S002","skill","SQL")]],"experience":[]})
    kwargs = dict(cache_dir=tmp_path, backend="test")
    first, hit = extract_job_cached(doc, jd_send, **kwargs)
    assert not hit and first.structurally_complete
    replay, hit = extract_job_cached(doc, None, **kwargs)
    assert hit
    as_of = date(2026,1,1)
    comp = compare_resume_experience(replay, r, as_of=as_of)
    assert comp == compare_resume_experience(first, r, as_of=as_of)
    assert comp["candidate_experience"]["overall_months"] == 9
    assert comp["fit_score"]["counts"] == {"met":1}
    hits = retrieve(r, ["Create user flows"], embed)
    out = review(r, comp, jd, hits, lambda _: reply(decision(source_ids=["S003"])))
    assert out["reviews"][0]["status"] == "accepted"
    assert out["reviews"][0]["sources"]["S003"]["evidence"]["quote"] == "- Created\n\n  UX flows."
    record = dict(id=job_id, job_description=jd, job_title="Product Owner", source="test")
    assert snapshot([record], [comp], r)["jobs"][0]["mentions"][0]["alias"] == "sql"
    path, = tmp_path.glob("*.json")
    path.write_text("invalid")
    with pytest.raises(CacheMissError):
        extract_job_cached(doc, None, **kwargs)


@pytest.mark.parametrize("rows", [[], [FIX,FIX], [{**FIX,"title":"Manager"}],
                                  [{**FIX,"source_id":"S001"}]])
def test_failed_repair_is_bounded(rows):
    responses = iter([initial(), response(dict(activities=rows))])
    with pytest.raises(ValueError):
        extract_resume(TEXT, "r", lambda _: next(responses))


def test_no_retry_for_truncation():
    values = iter([{**initial(), "done_reason":"length"}])
    with pytest.raises(ValueError):
        extract_resume(TEXT, "r", lambda _: next(values))


def test_unsupported_skill_degrades_coverage(capsys):
    value = response(dict(activities=[FIX], skills=[dict(source_id="S005", name="Python")]))
    r = extract_resume(TEXT, "r", lambda _: value)
    assert not r.skills and r.extraction_version == VERSION
    assert "S005" in capsys.readouterr().err


def test_missing_cache_does_not_create_data(tmp_path):
    doc = process_document("abc", "job_description", "Skills\n- SQL")
    with pytest.raises(CacheMissError):
        extract_job_cached(doc, None, cache_dir=tmp_path, backend="test")
    assert list(tmp_path.iterdir()) == []
