"""Phase B.1 contract regressions, including the captured live failure shapes."""

from __future__ import annotations

import json
import unittest
from unittest.mock import Mock

import test_job_intelligence_extraction as phase_b_tests
from job_intelligence import (
    JobExtractionInput,
    classify_fields,
    extract_job,
    normalize_job,
)
from job_intelligence.contracts import build_registry, build_tasks, response_schema
from job_intelligence.extraction import prepare_sources
from test_job_intelligence_extraction import fixture


def request_parts(row):
    normalized = normalize_job(row)
    policy = classify_fields(normalized)
    tasks = build_tasks(
        [p.field_name for p in policy if p.extraction_allowed],
        [p.field_name for p in policy if p.contradiction_check],
    )
    registry = build_registry(
        prepare_sources(JobExtractionInput.model_validate(row)), tasks
    )
    return tasks, registry


def response_for(row, updates=None):
    tasks, _ = request_parts(row)
    content = {task.task_id: {"disposition": "not_found"} for task in tasks}
    content.update(updates or {})
    return {"tasks": content}


def fact(value, quote, source_id="S1"):
    return {"value": value, "source_id": source_id, "quote": quote}


def found(*candidates):
    return {"disposition": "found", "candidates": list(candidates)}


def compensation(
    quote,
    *,
    amount=80000,
    classification="base_salary",
    period="monthly",
    currency="INR",
):
    return {
        "amount_min": amount,
        "amount_max": None,
        "currency": currency,
        "pay_period": period,
        "compensation_type": classification,
        "source_id": "S1",
        "quote": quote,
    }


class ContractRegressionTest(unittest.TestCase):
    setUp = phase_b_tests.OfflineExtractionTest.setUp

    def run_content(self, row, content, **provider):
        response = content if isinstance(content, str) else json.dumps(content)
        self.transport = Mock(
            return_value={
                "response": response,
                "done": True,
                "done_reason": "stop",
                **provider,
            }
        )
        return extract_job(
            row, ollama_call=self.transport, model_name="offline-test-model"
        )

    def test_captured_original_all_null_is_not_complete_task_accounting(self):
        row = fixture()
        result = self.run_content(
            row,
            {
                "fields": None,
                "skills": None,
                "compensation": None,
                "contradictions": None,
            },
        )
        self.assertEqual(result.inference_status, "parse_failed")
        self.assertEqual(result.extraction_status, "incomplete")
        self.assertTrue(result.diagnostics.task_accounting.missing)
        self.assertTrue(result.diagnostics.provider_completed)
        self.assertFalse(result.metadata.full_source_processed)

    def test_missing_dispositions_are_incomplete_despite_provider_success(self):
        row = fixture()
        response = response_for(row)
        del response["tasks"]["remote_policy"]
        result = self.run_content(row, response)
        self.assertEqual(result.inference_status, "succeeded")
        self.assertEqual(result.extraction_status, "incomplete")
        self.assertEqual(result.diagnostics.task_accounting.missing, ["remote_policy"])
        self.assertFalse(result.metadata.full_source_processed)

    def test_duplicate_task_identifiers_are_rejected_without_picking_one(self):
        text = "This position is remote."
        row = fixture(text)
        content = response_for(row)
        pairs = [
            json.dumps(key) + ":" + json.dumps(value)
            for key, value in content["tasks"].items()
        ]
        pairs.append('"remote_policy":' + json.dumps(found(fact("remote", text))))
        result = self.run_content(row, '{"tasks":{' + ",".join(pairs) + "}}")
        self.assertIsNone(result.fields.remote_policy)
        self.assertEqual(
            result.diagnostics.task_accounting.duplicate, ["remote_policy"]
        )
        self.assertEqual(result.extraction_status, "incomplete")

    def test_unsolicited_identifier_does_not_erase_valid_requested_field(self):
        text = "This position is remote."
        row = fixture(text)
        result = self.run_content(
            row,
            response_for(
                row,
                {
                    "remote_policy": found(fact("remote", text)),
                    "invented_task": {"disposition": "not_found"},
                },
            ),
        )
        self.assertEqual(result.fields.remote_policy, "remote")
        self.assertEqual(
            result.diagnostics.task_accounting.unsolicited, ["invented_task"]
        )
        self.assertEqual(result.extraction_status, "incomplete")

    def test_legitimate_all_unknowns_are_accounted_not_independent_absence_proof(self):
        row = fixture("Details will be discussed.")
        result = self.run_content(row, response_for(row))
        self.assertEqual(result.diagnostics.task_accounting.status, "complete")
        self.assertTrue(result.diagnostics.all_unknown_response)
        self.assertTrue(result.diagnostics.empty_useful_content)
        self.assertNotEqual(result.extraction_status, "incomplete")
        self.assertEqual(result.metrics.accepted_llm_field_count, 0)
        self.assertFalse(result.manual_inspection_required)

    def test_not_found_cannot_contain_a_fabricated_value(self):
        row = fixture()
        result = self.run_content(
            row,
            response_for(
                row, {"remote_policy": {"disposition": "not_found", "value": "remote"}}
            ),
        )
        self.assertIn("remote_policy", result.diagnostics.task_accounting.invalid)
        self.assertIsNone(result.fields.remote_policy)

    def test_found_candidate_must_include_quote(self):
        row = fixture("This position is remote.")
        result = self.run_content(
            row,
            response_for(
                row, {"remote_policy": found({"value": "remote", "source_id": "S1"})}
            ),
        )
        self.assertIsNone(result.fields.remote_policy)
        self.assertIn("remote_policy", result.diagnostics.task_accounting.invalid)
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code, "invalid_candidate_schema"
        )

    def test_invalid_source_identifier_cannot_be_grounded(self):
        text = "This position is remote."
        row = fixture(text)
        result = self.run_content(
            row,
            response_for(row, {"remote_policy": found(fact("remote", text, "S999"))}),
        )
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code, "unsupported_source_id"
        )
        self.assertIsNone(result.fields.remote_policy)

    def test_source_identifier_must_be_relevant_to_the_field(self):
        row = fixture("Visa sponsorship is available.")
        _, registry = request_parts(row)
        company = next(source for source in registry if source.source_path == "company")
        result = self.run_content(
            row,
            response_for(
                row,
                {
                    "visa_sponsorship": found(
                        fact(True, company.text, company.source_id)
                    )
                },
            ),
        )
        self.assertIsNone(result.fields.visa_sponsorship)
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code,
            "source_id_not_relevant_to_field",
        )

    def test_fabricated_quote_is_rejected(self):
        row = fixture()
        result = self.run_content(
            row,
            response_for(
                row,
                {
                    "visa_sponsorship": found(
                        fact(True, "Visa sponsorship is available.")
                    )
                },
            ),
        )
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code, "fabricated_evidence"
        )

    def test_python_derives_character_offsets_and_real_path(self):
        quote = "This position is remote."
        row = fixture("₹ — About us. " + quote)
        result = self.run_content(
            row, response_for(row, {"remote_policy": found(fact("remote", quote))})
        )
        evidence = next(
            item for item in result.evidence if item.field_name == "remote_policy"
        )
        self.assertEqual(evidence.source_path, "job_description")
        self.assertEqual(evidence.start_pos, row["job_description"].index(quote))
        self.assertEqual(
            evidence.original_value[evidence.start_pos : evidence.end_pos], quote
        )

    def test_repeated_quotes_remain_ambiguous(self):
        quote = "This position is remote."
        row = fixture(quote + "\n" + quote)
        result = self.run_content(
            row, response_for(row, {"remote_policy": found(fact("remote", quote))})
        )
        self.assertIsNone(result.fields.remote_policy)
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code,
            "repeated_evidence_requires_offsets",
        )

    def test_model_offsets_are_not_in_the_new_contract(self):
        quote = "This position is remote."
        row = fixture(quote)
        proposed = fact("remote", quote)
        proposed.update(start_pos=0, end_pos=len(quote))
        result = self.run_content(
            row, response_for(row, {"remote_policy": found(proposed)})
        )
        self.assertIsNone(result.fields.remote_policy)
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code, "invalid_candidate_schema"
        )

    def test_captured_original_malformed_contradictions_are_unverified_not_lost(self):
        row = fixture(
            "This position is fully remote. Strong SQL skills are required.", "naukri"
        )
        original = {
            "fields": None,
            "skills": None,
            "compensation": None,
            "contradictions": [
                {
                    "field_name": "remote_policy",
                    "value": "remote",
                    "evidence": "This position is fully remote.",
                    "end_pos": 40,
                },
                {
                    "field_name": "remote_policy",
                    "value": "onsite",
                    "evidence": "raw_source_data.wfhType: office",
                    "end_pos": 34,
                },
                {
                    "field_name": "remote_policy",
                    "value": "onsite",
                    "evidence": "raw_source_data.workModeLabel: Office",
                    "end_pos": 38,
                },
            ],
        }
        result = self.run_content(row, original)
        self.assertEqual(result.fields.remote_policy, "onsite")
        self.assertFalse(result.review_required)
        self.assertTrue(result.manual_inspection_required)
        self.assertEqual(len(result.unverified_conflicts), 1)
        self.assertFalse(result.unverified_conflicts[0].verified)
        self.assertEqual(
            result.unverified_conflicts[0].candidate, original["contradictions"][0]
        )

    def test_valid_contradiction_preserves_deterministic_and_jd_evidence(self):
        text = "This position is fully remote."
        row = fixture(text, "naukri")
        result = self.run_content(
            row, response_for(row, {"check_remote_policy": found(fact("remote", text))})
        )
        self.assertEqual(result.fields.remote_policy, "onsite")
        self.assertTrue(result.review_required)
        self.assertTrue(result.manual_inspection_required)
        self.assertFalse(result.unverified_conflicts)
        flag = next(
            flag for flag in result.review_flags if flag.field_name == "remote_policy"
        )
        self.assertTrue(flag.existing_evidence)
        self.assertEqual(flag.conflicting_evidence[0].source_snippet, text)

    def test_rejected_contradiction_is_visible_without_verified_flag(self):
        text = "This position is fully remote."
        row = fixture(text, "naukri")
        result = self.run_content(
            row,
            response_for(
                row, {"check_remote_policy": found(fact("remote", text, "S999"))}
            ),
        )
        self.assertFalse(result.review_flags)
        self.assertEqual(result.extraction_status, "requires_inspection")
        self.assertTrue(result.manual_inspection_required)
        self.assertFalse(result.review_required)
        self.assertEqual(
            result.unverified_conflicts[0].reason_code, "unsupported_source_id"
        )

    def test_corroboration_is_not_a_contradiction_even_when_reported_found(self):
        row = fixture("This position is onsite.", "naukri")
        result = self.run_content(
            row,
            response_for(
                row,
                {"check_remote_policy": found(fact("onsite", row["job_description"]))},
            ),
        )
        self.assertFalse(result.review_required)
        self.assertFalse(result.unverified_conflicts)
        self.assertEqual(result.metrics.accepted_llm_field_count, 0)

    def test_money_semantic_filters_still_reject_misclassified_traps(self):
        quotes = [
            "INR 3,000 per month as a communication allowance.",
            "Annual performance bonus of INR 100,000.",
            "The company generates INR 50 crore in revenue annually.",
        ]
        row = fixture(" ".join(quotes))
        candidates = [
            compensation(quotes[0], amount=3000),
            compensation(quotes[1], amount=100000, period="annual"),
            compensation(quotes[2], amount=50, period="annual"),
        ]
        result = self.run_content(
            row, response_for(row, {"compensation": found(*candidates)})
        )
        self.assertIsNone(result.fields.salary_min)
        self.assertIsNone(result.fields.currency)
        self.assertEqual(result.metrics.rejected_candidate_count, 3)

    def test_original_positive_control_now_exercises_all_business_rules(self):
        salary = "Monthly base salary of INR 80,000."
        remote = "This is a fully remote position."
        skills = "Strong SQL and Python skills are required."
        visa = "Visa sponsorship is not available for this position."
        row = fixture(f"{salary} {remote} {skills} {visa}")
        result = self.run_content(
            row,
            response_for(
                row,
                {
                    "compensation": found(compensation(salary)),
                    "remote_policy": found(fact("fully remote", remote)),
                    "skills": found(fact("SQL", skills), fact("Python", skills)),
                    "visa_sponsorship": found(fact(False, visa)),
                },
            ),
        )
        self.assertEqual(
            (
                result.fields.salary_min,
                result.fields.salary_max,
                result.fields.currency,
            ),
            (960000, 960000, "INR"),
        )
        self.assertEqual(result.fields.remote_policy, "remote")
        self.assertEqual(result.fields.skills, ["SQL", "Python"])
        self.assertIs(result.fields.visa_sponsorship, False)
        self.assertIn(
            "monthly_x12_v1",
            next(
                item
                for item in result.diagnostics.candidates
                if item.kind == "compensation"
            ).transformation_rules,
        )

    def test_real_same_sentence_skill_negation_is_still_rejected(self):
        text = "No SQL experience is required."
        row = fixture(text)
        result = self.run_content(
            row, response_for(row, {"skills": found(fact("SQL", text))})
        )
        self.assertIsNone(result.fields.skills)
        self.assertEqual(
            result.diagnostics.candidates[0].reason_code, "negated_skill_requirement"
        )

    def test_invalid_skill_does_not_erase_valid_individual_skill(self):
        text = "Required skills: SQL and Python."
        row = fixture(text)
        result = self.run_content(
            row,
            response_for(
                row,
                {
                    "skills": found(
                        fact("SQL", text), {"value": "Python", "source_id": "S1"}
                    )
                },
            ),
        )
        self.assertEqual(result.fields.skills, ["SQL"])
        self.assertEqual(result.metrics.rejected_candidate_count, 1)
        self.assertEqual(result.extraction_status, "incomplete")

    def test_dynamic_schema_contains_only_requested_task_ids_and_source_ids(self):
        row = fixture()
        tasks, registry = request_parts(row)
        schema = response_schema(tasks, registry)
        self.assertEqual(
            set(schema["$defs"]["RequestedTasks"]["properties"]),
            {task.task_id for task in tasks},
        )
        self.assertEqual(
            schema["$defs"]["ScalarFact"]["properties"]["source_id"]["enum"],
            [source.source_id for source in registry],
        )
        self.assertNotIn("start_pos", schema["$defs"]["ScalarFact"]["properties"])
        self.assertNotIn("source_path", schema["$defs"]["ScalarFact"]["properties"])
        self.assertIn("quote", schema["$defs"]["ScalarFact"]["required"])

    def test_compensation_is_one_task_rather_than_three_canonical_fields(self):
        tasks, _ = request_parts(fixture())
        self.assertEqual(
            [task.task_id for task in tasks if task.kind == "compensation"],
            ["compensation"],
        )
        self.assertFalse(
            {"salary_min", "salary_max", "currency"}.intersection(
                task.task_id for task in tasks
            )
        )

    def test_source_registry_is_deterministic_and_retains_original_text(self):
        row = fixture("  This position is remote.  ")
        _, first = request_parts(row)
        _, second = request_parts(row)
        self.assertEqual(first, second)
        self.assertEqual(first[0].source_path, "job_description")
        self.assertEqual(first[0].text, row["job_description"])


if __name__ == "__main__":
    unittest.main()
