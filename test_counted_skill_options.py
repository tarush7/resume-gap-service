import json

import pytest

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_engine import extract_job
from career_intelligence.fit_score import score_fit
from career_intelligence.semantic_review import review_targets
from career_intelligence.skill_fit import SKILLS_VERSION, evaluate_skills, preserve_minimum_options
from test_retrieval_context import resume


OPTIONS = [
    "Vulnerability Management", "Risk Prioritization", "Cloud Posture",
    "Compliance", "Threat Detection", "Security Operations",
]
QUOTE = "- Strong understanding of at least two: " + ", ".join(OPTIONS[:-1]) + ", or " + OPTIONS[-1]


def group(*results, quote=QUOTE, names=OPTIONS):
    return {
        "level": "required", "relation": "any_of", "result": "met",
        "skills": [{"name": name, "result": result} for name, result in zip(names, results)],
        "job_evidence": {"quote": quote, "document_id": "qualys", "start_pos": 0, "end_pos": len(quote)},
    }


@pytest.mark.parametrize("outcomes,expected", [
    (["not_evidenced"] * 6, "not_evidenced"),
    (["met"] + ["not_evidenced"] * 5, "not_evidenced"),
    (["met", "unknown"] + ["not_evidenced"] * 4, "unknown"),
    (["met", "review"] + ["not_evidenced"] * 4, "review"),
    (["met", "not_evidenced", "met"] + ["not_evidenced"] * 3, "met"),
])
def test_two_of_six_uses_distinct_options(outcomes, expected):
    checked = preserve_minimum_options(group(*outcomes))
    assert checked["minimum_required"] == 2
    assert checked["option_count"] == 6
    assert checked["result"] == expected


@pytest.mark.parametrize("quote", [
    "Experience in at least 2 of the following: SQL, Python, or Rust.",
    "Experience in at least 2 of: SQL, Python, or Rust.",
    "Experience in at least two of SQL, Python, or Rust.",
])
def test_common_counted_list_forms(quote):
    check = group("met", "met", "unknown", quote=quote, names=["Rust", "SQL", "Python"])
    assert preserve_minimum_options(check)["result"] == "met"


def test_partial_extraction_or_duplicate_options_go_to_review():
    for names in (OPTIONS[:2], [*OPTIONS[:5], OPTIONS[0]]):
        checked = preserve_minimum_options(group(*(["met"] * len(names)), names=names))
        assert checked["result"] == "review"
        assert checked["reason"] == "unverified_minimum_options"


def test_old_comparisons_preserve_count_in_scoring_and_advisory_json():
    old = group("unknown", "not_evidenced", "not_evidenced", "met", "not_evidenced", "not_evidenced")
    report = dict(job_id="qualys", skill_checks=[old], experience_checks=[], structurally_complete=True)
    score = score_fit(report)
    assert score["counts"] == {"unknown": 1}
    targets = list(review_targets(report, QUOTE))
    assert [row["requirement"] for row in targets] == [name for name in OPTIONS if name != "Compliance"]
    assert all(row["group_result"] == "unknown" for row in targets)
    assert all((row["minimum_required"], row["option_count"]) == (2, 6) for row in targets)
    assert old["result"] == "met"


def test_extracted_skill_group_keeps_count_without_llm_schema_changes():
    document = process_document("qualys", "job_description", QUOTE)
    data = {
        "facts": [{"source_id": "S001", "kind": "skill", "level": "required",
                   "relation": "any_of", "names": OPTIONS}],
        "experience": [],
    }
    response = {"done": True, "done_reason": "stop", "message": {"content": json.dumps(data)}}
    extracted = extract_job(document, lambda _: response)
    r = resume("- Built audit reports.").model_copy(update={"extraction_version": SKILLS_VERSION})
    checked, = evaluate_skills(extracted, r)
    assert extracted.structurally_complete
    assert checked["minimum_required"] == 2
    assert checked["option_count"] == 6
    assert checked["result"] == "not_evidenced"


def test_ordinary_or_and_duration_check_keep_legacy_behavior():
    for quote in ("Experience with SQL or Python", "At least two years of experience in SQL or Python"):
        check = group("met", "not_evidenced", quote=quote, names=["SQL", "Python"])
        assert preserve_minimum_options(check) == check
