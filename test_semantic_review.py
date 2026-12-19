import copy
import json
import sys

import httpx
import pytest

from career_intelligence.extraction_planner import PlannerConfig
from career_intelligence.resume_retrieval import retrieve
from career_intelligence.semantic_review import main, review
from test_retrieval_context import resume, embed


def inputs(names=("Create user flows",), text="- Created\n\n  UX flows."):
    r = resume(text)
    jd = " | ".join(names)
    comparison = dict(job_id="j", resume_version="v1", structurally_complete=True,
                      fit_score={"status": "unassessed"}, capability_checks=[
        dict(deliverable=n, result="partial", job_evidence={
            "quote": n, "start_pos": jd.index(n), "end_pos": jd.index(n) + len(n)
        }) for n in names])
    return r, comparison, jd, retrieve(r, names, embed)


def reply(*decisions):
    return {"done": True, "done_reason": "stop",
            "message": {"content": json.dumps({"decisions": decisions})}}


def decision(**kw):
    return dict(dict(id="R001", result="demonstrated", source_ids=["S001"],
                     explanation="Action and deliverable occur together."), **kw)


def test_valid_cited_review_no_mutation():
    data = inputs()
    original = copy.deepcopy(data)

    def send(payload):
        assert payload["think"] is False
        content = json.loads(payload["messages"][1]["content"])
        assert content["sources"] == {"S001": data[0].document.text}
        assert content["items"][0]["allowed"] == ["S001"]
        assert "fit_score" not in str(payload)
        return reply(decision())

    result = review(*data, send)
    row, = result["reviews"]
    assert row["result"] == "demonstrated" and row["status"] == "accepted"
    assert row["sources"][row["cited_ids"][0]]["source_ids"] == ["S001", "S002"]
    assert data == original and not result["score_changed"]


@pytest.mark.parametrize("response,status", [
    (None, "incomplete"), ({"done": False}, "incomplete"),
    ({"done": True, "done_reason": "length"}, "truncated"),
    ({"done": True, "done_reason": "stop", "message": {"content": "{"}}, "invalid_response"),
    (reply(decision(score=100)), "invalid_response"),
    (reply(decision(result="met")), "invalid_response"),
    (reply(decision(id="R999")), "mismatched_decisions"),
    (reply(decision(), decision()), "mismatched_decisions"),
    (reply(decision(source_ids=["S999"])), "invalid_citation"),
    (reply(decision(source_ids=[])), "invalid_citation"),
    (reply(decision(result="partial", source_ids=[])), "invalid_citation"),
    (reply(decision(source_ids=["S001", "S001"])), "invalid_citation"),
    (reply(decision(result="not_evidenced")), "invalid_citation"),
])
def test_rejections(response, status):
    result = review(*inputs(), lambda _: response)
    assert result["unresolved_request_ids"] == ["R001"]
    row, = result["reviews"]
    assert row["status"] == status and row["result"] is None


def test_bounded_transport_failure():
    def send(payload):
        if json.loads(payload["messages"][1]["content"])["items"][0]["id"] == "R001":
            raise httpx.ReadTimeout("private payload")
        return reply(decision(id="R005"))
    result = review(*inputs([f"Task {n}" for n in range(5)]), send)
    assert result["calls"] == 2 and len(result["unresolved_request_ids"]) == 4
    assert "private payload" not in str(result)
    assert result["reviews"][-1]["result"] == "demonstrated"


def test_negation():
    out = review(*inputs(text="- Never created UX flows."), lambda _: reply(decision()))
    assert out["reviews"][0]["status"] == "negated_evidence"


def test_skill_preserves_or_logic_and_duration_is_deferred():
    r, comp, jd, hits = inputs(["Python", "1–2 years of experience"])
    group = comp["capability_checks"].pop(0)
    comp["skill_checks"] = [{**group, "relation": "any_of", "skills": [
        {"name": "Python", "result": "unknown"}, {"name": "SQL", "result": "met"}
    ]}]
    result = review(r, comp, jd, hits)
    assert result["calls"] == 0
    duration, skill = result["reviews"]
    assert duration["status"] == "deferred_duration"
    assert skill["status"] == "planned" and skill["relation"] == "any_of"


def test_no_candidates_and_budget():
    result = review(*inputs(["Build hardware"]), method="lexical")
    assert result["reviews"][0]["status"] == "no_candidates"
    result = review(*inputs(), config=PlannerConfig(workload_cap=5))
    assert result["reviews"][0]["status"] == "over_budget"
    assert result["attempts"] == []


def test_wrong_job_or_resume_refused_before_call():
    r, comp, jd, hits = inputs()
    with pytest.raises(ValueError):
        review(r, comp, "X" + jd, hits, lambda _: pytest.fail())
    with pytest.raises(ValueError):
        review(r, comp, jd, hits, queries=["Different"])
    with pytest.raises(ValueError):
        review(r, {**comp, "resume_version": "bad"}, jd, hits)
    with pytest.raises(ValueError):
        review(r, {**comp, "structurally_complete": False}, jd, hits)


def test_cross_item_citation_rejected():
    r, comp, jd, hits = inputs(["SQL", "Rust"], "- Built SQL reports.\n- Used Rust.")
    out = review(r, comp, jd, hits, lambda _: reply(
        decision(source_ids=["S002"]), decision(id="R002", source_ids=["S002"])), method="lexical")
    assert out["unresolved_request_ids"] == ["R001"]
    assert out["reviews"][1]["status"] == "accepted"


def test_cli_dry_run(tmp_path, monkeypatch, capsys):
    r, comp, jd, hits = inputs()
    paths = [tmp_path / str(i) for i in range(4)]
    for path, value in zip(paths, [r.model_dump(), comp, hits, {"jobs": [{"id":"j","job_description":jd}]}]):
        path.write_text(json.dumps(value))
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["review", *map(str, paths[:3]), "--jobs", str(paths[3]), "--dry-run"])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["dry_run"]


def test_summary_separates_model_abstentions_and_failed_calls():
    r, comp, jd, hits = inputs(["Create user flows", "Write PRDs"])
    out = review(r, comp, jd, hits, lambda _: reply(
        decision(result="unknown", source_ids=[]), decision(id="R002", source_ids=["S999"])))
    assert out["proposed_outcomes"] == {"unknown": 1}
    assert out["status_counts"] == {"accepted":1,"invalid_citation":1}
    assert out["unresolved_request_ids"] == ["R002"]
