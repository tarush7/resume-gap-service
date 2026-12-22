from datetime import date
import json

from career_intelligence.review_job import run_job_review
from test_retrieval_context import embed, resume
from test_semantic_review import decision, reply


def jd_reply():
    return {
        "done": True, "done_reason": "stop",
        "message": {"content": json.dumps({
            "facts": [{"source_id": "S001", "kind": "responsibility",
                       "names": ["Create user flows"], "level": "required",
                       "relation": "unspecified"}],
            "experience": [],
        })},
    }


def test_review_job_saves_all_stages_and_reuses_jd_extraction(tmp_path):
    r = resume("- Created\n\n  UX flows for onboarding.")
    job = {
        "id": "example",
        "company": "Example",
        "job_title": "Product Manager",
        "job_description": "- Create user flows.",
    }
    calls = []

    def send(payload):
        if payload["format"]["title"] == "ReviewReply":
            content = json.loads(payload["messages"][1]["content"])
            calls.append("review")
            assert content["items"][0]["sources"] == {"S001": r.document.text}
            return reply(decision())
        calls.append("extract")
        return jd_reply()

    for run in ("first", "second"):
        output = tmp_path / run
        report = run_job_review(
            r, job, output_dir=output, cache_dir=tmp_path / "cache",
            backend="http://fixture", as_of=date(2026, 12, 22), send=send, make_embed=lambda: embed,
        )
        assert report["status_counts"] == {"accepted": 1}
        assert report["reviews"][0]["cited_ids"] == ["S001"]
        assert report["score_changed"] is False
        assert {file.name for file in output.iterdir()} == {
            "comparison.json", "retrieval.json", "review.json", "job-review.html",
        }
        assert json.loads((output / "review.json").read_text()) == report
        html = (output / "job-review.html").read_text()
        assert "Example · Product Manager" in html
        assert "UX flows for onboarding." in html
    assert calls == ["extract", "review", "review"]


def test_review_job_skips_embeddings_when_comparison_resolves_the_check(tmp_path):
    def send(payload):
        assert payload["format"]["title"] == "GroupedExtractionResult"
        return jd_reply()

    def make_embed():
        raise AssertionError("No qualitative checks need retrieval")

    output_dir = tmp_path / "result"
    report = run_job_review(
        resume("- Created user flows for onboarding."),
        {"id": "example", "job_description": "- Create user flows."},
        output_dir=output_dir, cache_dir=tmp_path / "cache", backend="http://fixture",
        as_of=date(2026, 12, 22), send=send, make_embed=make_embed,
    )
    assert report["calls"] == 0
    assert report["reviews"] == []
    comparison = json.loads((output_dir / "comparison.json").read_text())
    assert comparison["capability_checks"][0]["result"] == "demonstrated"
