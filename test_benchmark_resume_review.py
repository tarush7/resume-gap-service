import json

import pytest

from benchmarks.benchmark_resume_review import examples, evaluate, mock_vectors, mock_reply


def test_fixture_and_wrapped_evidence():
    report = evaluate(*examples(), mock_vectors, mock_reply)
    assert report["jobs"] == 3 and report["checks"] == 9
    assert report["matched"] == 9 and report["false_credit"] == 0
    assert report["retrieval"]["lexical"]["context_hits"] == 5
    hybrid = report["retrieval"]["hybrid"]
    assert hybrid["raw_hits"] == 5 and hybrid["context_hits"] == 6


def test_explicit_credit_on_related_quote_is_a_failure():
    def send(payload):
        result = mock_reply(payload)
        data = json.loads(result["message"]["content"])
        for d in data["decisions"]:
            if d["result"] == "partial":
                d["result"] = "demonstrated"
        result["message"]["content"] = json.dumps(data)
        return result
    report = evaluate(*examples(), mock_vectors, send)
    assert report["false_credit"] == 1 and report["matched"] == 8


def test_bad_reply_and_missing_labels_are_not_success():
    report = evaluate(*examples(), mock_vectors, lambda _: {})
    assert report["protocol_failures"] == 9 and report["matched"] == 0
    r, jobs, cases = examples()
    with pytest.raises(ValueError):
        evaluate(r, jobs, cases + cases, mock_vectors, mock_reply)
    cases[0].support = "nonexistent evidence"
    with pytest.raises(ValueError):
        evaluate(r, jobs, cases, mock_vectors, mock_reply)


def test_missing_jd_span_blocks_all_inference():
    r, jobs, cases = examples()
    jobs["platform"] = "unrelated"
    with pytest.raises(ValueError):
        evaluate(r, jobs, cases, lambda _: pytest.fail(), lambda _: pytest.fail())
