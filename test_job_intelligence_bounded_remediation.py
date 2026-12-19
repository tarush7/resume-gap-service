"""Offline regressions for one bounded context/location remediation cycle."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import Mock

from job_intelligence import JobExtractionInput, extract_job, normalize_job
from job_intelligence.adapters import NORMALIZATION_VERSION, _parse_location
from job_intelligence.contracts import build_registry, build_tasks
from job_intelligence.deterministic import apply_jd_rules
from job_intelligence.extraction import prepare_sources
from job_intelligence.prompts import NUM_CTX, estimate_context_tokens
from job_intelligence.schemas import RawFieldCandidate, RawSkillCandidate
from job_intelligence.validators import (
    CandidateRejected,
    validate_scalar,
    validate_skill,
)
from test_job_intelligence_extraction import fixture

SAVED = Path(__file__).parent / "verification/job-intelligence-phase-b-1"


def unlocated(text):
    row = fixture(text, location=None)
    row["raw_source_data"]["payload"]["location"] = None
    return row


def deterministic(row):
    sources = prepare_sources(JobExtractionInput.model_validate(row))
    return apply_jd_rules(normalize_job(row), sources)


def run_unknown(row):
    def transport(payload):
        body = json.loads(payload["prompt"].split("\n", 1)[1])
        return {
            "done": True,
            "done_reason": "stop",
            "response": json.dumps(
                {
                    "tasks": {
                        task["id"]: {"disposition": "not_found"}
                        for task in body["tasks"]
                    }
                }
            ),
        }

    call = Mock(side_effect=transport)
    result = extract_job(row, ollama_call=call, model_name="offline-test-model")
    return result, call


class BoundedRemediationTest(unittest.TestCase):
    def test_conflicting_metadata_cannot_be_resolved_by_jd_rule(self):
        row = fixture("Work location: London, UK")
        row["raw_source_data"]["payload"]["location"] = "Mumbai, Maharashtra, India"
        result, _ = run_unknown(row)
        self.assertIsNone(result.fields.city)
        self.assertEqual(
            next(
                p.category
                for p in result.metadata.eligibility
                if p.field_name == "city"
            ),
            "conflict_blocked",
        )
        self.assertTrue(result.review_required)
        self.assertTrue(
            any(
                s.reason_code == "blocked_location_requires_inspection"
                for s in result.unverified_conflicts
            )
        )

    def test_ambiguous_label_prevents_country_rule_choosing_one(self):
        result, _ = run_unknown(
            unlocated("Work location: India or Canada\nRemote (India-based)")
        )
        self.assertIsNone(result.fields.country)
        self.assertTrue(result.manual_inspection_required)
        self.assertFalse(result.review_required)
        self.assertTrue(
            any(
                s.reason_code == "ambiguous_job_locations"
                for s in result.unverified_conflicts
            )
        )

    def test_country_scoped_region_codes_are_not_cities(self):
        for location, country in (
            ("MH, IN", "India"),
            ("KA, IN", "India"),
            ("NY, US", "United States"),
            ("CA, US", "United States"),
            ("ON, Canada", "Canada"),
            ("NSW, Australia", "Australia"),
        ):
            with self.subTest(location=location):
                values, ambiguous = _parse_location(location)
                self.assertFalse(ambiguous)
                self.assertEqual(values, {"country": country})

    def test_city_region_country_triplets_still_normalize(self):
        self.assertEqual(
            _parse_location("Mumbai, MH, IN"),
            ({"city": "Mumbai", "country": "India"}, False),
        )
        self.assertEqual(
            _parse_location("Toronto, ON, Canada"),
            ({"city": "Toronto", "country": "Canada"}, False),
        )

    def test_region_names_are_not_cities_in_triplets(self):
        values, _ = _parse_location("Maharashtra, Maharashtra, India")
        self.assertEqual(values, {"country": "India"})

    def test_structured_city_region_is_not_promoted_to_city(self):
        values, _ = _parse_location({"city": "MH", "country": "IN"})
        self.assertEqual(values, {"country": "India"})

    def test_unsupported_country_is_not_inferred_from_region(self):
        values, ambiguous = _parse_location("MH, Unknownland")
        self.assertTrue(ambiguous)
        self.assertEqual(values, {})

    @unittest.skipUnless(SAVED.parent.exists(), "Private verification directory not supplied")
    def test_normalization_version_increment_and_raw_region_evidence(self):
        row = json.loads((SAVED / "real_indeed/input.json").read_text())
        result = normalize_job(row)
        self.assertEqual(NORMALIZATION_VERSION, "job_normalization_v2")
        self.assertIsNone(result.fields.city)
        self.assertEqual(result.fields.country, "India")
        self.assertTrue(
            any(
                e.original_value == "MH, IN"
                for e in result.evidence
                if e.field_name == "country"
            )
        )

    def test_equivalent_jd_dedup_preserves_both_original_texts(self):
        original = "Required skills: R&D.\nWork location: London, UK"
        alternate = "Required skills: R&amp;D.\n\nWork location: London, UK"
        row = unlocated(original)
        row["raw_source_data"]["payload"]["descriptionText"] = alternate
        sources = prepare_sources(JobExtractionInput.model_validate(row))
        registry = build_registry(
            sources, build_tasks(["skills", "city", "country"], [])
        )
        descriptions = [r for r in registry if r.source_path == "job_description"]
        self.assertEqual(len(descriptions), 1)
        self.assertEqual(descriptions[0].text, original)
        self.assertEqual(
            descriptions[0].equivalent_sources,
            {"raw_source_data.payload.descriptionText": alternate},
        )

    def test_materially_different_jds_are_not_deduplicated(self):
        row = unlocated("Required skills: Rust.")
        row["raw_source_data"]["payload"]["descriptionText"] = "Required skills: Go."
        registry = build_registry(
            prepare_sources(JobExtractionInput.model_validate(row)),
            build_tasks(["skills"], []),
        )
        self.assertEqual(
            [r.text for r in registry],
            ["Required skills: Rust.", "Required skills: Go."],
        )

    def test_same_text_different_relevance_does_not_merge(self):
        registry = build_registry(
            {"company": "London", "location": "London"},
            build_tasks(["city"], ["company"]),
        )
        self.assertEqual(len(registry), 2)
        self.assertNotEqual(registry[0].fields, registry[1].fields)

    @unittest.skipUnless(SAVED.parent.exists(), "Private verification directory not supplied")
    def test_saved_linkedin_fits_with_full_jd_supplied_once(self):
        row = json.loads((SAVED / "real_linkedin/input.json").read_text())
        result, call = run_unknown(row)
        self.assertEqual(call.call_count, 1)
        payload = call.call_args.args[0]
        body = json.loads(payload["prompt"].split("\n", 1)[1])
        self.assertEqual(
            sum(s["text"] == row["job_description"] for s in body["sources"]), 1
        )
        self.assertLessEqual(estimate_context_tokens(payload), NUM_CTX)
        self.assertEqual(result.diagnostics.task_accounting.status, "complete")
        self.assertEqual(
            result.diagnostics.context_estimate_breakdown["estimated_total"],
            result.diagnostics.estimated_context_tokens,
        )

    def test_real_long_nonduplicate_jd_still_triggers_context_guard(self):
        result, call = run_unknown(unlocated("Required skills: Rust.\n" * 4000))
        self.assertEqual(call.call_count, 0)
        self.assertEqual(result.diagnostics.skip_reason, "context_budget_exceeded")
        self.assertEqual(result.extraction_status, "incomplete")

    def test_remote_country_restriction_is_general_and_exact(self):
        for country in ("India", "Canada", "United Kingdom", "Australia"):
            with self.subTest(country=country):
                text = f"**Northstar Product | Remote ({country}-based) | 4+ years**"
                n, flags, signals, added = deterministic(unlocated(text))
                self.assertEqual(n.fields.country, country)
                self.assertIsNone(n.fields.city)
                self.assertEqual(added, ["country"])
                self.assertFalse(flags or signals)
                e = next(e for e in n.evidence if e.field_name == "country")
                self.assertEqual(text[e.start_pos : e.end_pos], e.source_snippet)
                self.assertEqual(e.original_value, text)
                self.assertEqual(
                    e.normalization_rule, "jd_remote_country_restriction_v1"
                )

    def test_no_country_from_incidental_mentions(self):
        for text in (
            "Our headquarters are in India.",
            "We collaborate with teams in India.",
            "Customers | Remote (India-based)",
            "Our client is based in Canada.",
            "Our offices are in London, UK.",
            "This role is not based in India.",
        ):
            with self.subTest(text=text):
                n, flags, signals, added = deterministic(unlocated(text))
                self.assertIsNone(n.fields.country)
                self.assertIsNone(n.fields.city)
                self.assertFalse(added or flags or signals)

    def test_remote_multiple_countries_remain_unknown(self):
        n, _, _, added = deterministic(unlocated("Remote (India/Canada-based)"))
        self.assertIsNone(n.fields.country)
        self.assertFalse(added)

    def test_markdown_multiline_location_has_original_offsets(self):
        text = "**Location:**  \n\nMumbai, Maharashtra, IN\n**Function:** Product"
        n, _, _, _ = deterministic(unlocated(text))
        self.assertEqual(n.fields.city, "Mumbai")
        self.assertEqual(n.fields.country, "India")
        for e in (e for e in n.evidence if e.field_name in ("city", "country")):
            self.assertEqual(text[e.start_pos : e.end_pos], e.source_snippet)
            self.assertIn("**Location:**", e.source_snippet)

    def test_explicit_based_in_location_and_country_only(self):
        for text, city, country in (
            ("This role is based in Paris, France.", "Paris", "France"),
            ("Applicants must reside in Canada.", None, "Canada"),
            ("Candidates must be based in India.", None, "India"),
            ("Work location: London", "London", None),
        ):
            with self.subTest(text=text):
                n, _, _, _ = deterministic(unlocated(text))
                self.assertEqual(n.fields.city, city)
                self.assertEqual(n.fields.country, country)

    def test_region_only_label_does_not_fabricate_city(self):
        for text in ("Location: MH", "Location: Maharashtra", "Location: CA"):
            with self.subTest(text=text):
                n, _, _, _ = deterministic(unlocated(text))
                self.assertIsNone(n.fields.city)

    def test_protected_city_contradiction_preserves_both_sources(self):
        row = fixture("Job location: Mumbai, Maharashtra, IN")
        n, flags, _, _ = deterministic(row)
        self.assertEqual(n.fields.city, "Bengaluru")
        flag = next(f for f in flags if f.field_name == "city")
        self.assertEqual(flag.conflicting_value, "Mumbai")
        self.assertTrue(flag.existing_evidence)
        self.assertTrue(flag.conflicting_evidence)

    def test_multiple_explicit_locations_do_not_choose_winner(self):
        result, _ = run_unknown(
            unlocated("Location: Paris, France\nWork location: London, UK")
        )
        self.assertIsNone(result.fields.city)
        self.assertIsNone(result.fields.country)
        self.assertTrue(result.review_required)
        self.assertEqual(
            next(
                p.category
                for p in result.metadata.eligibility
                if p.field_name == "city"
            ),
            "conflict_blocked",
        )

    def test_explicit_employer_label_creates_verified_review(self):
        row = fixture("**Employer:** Different Labs LLC")
        result, _ = run_unknown(row)
        self.assertEqual(result.fields.company, "Example Labs")
        flag = next(f for f in result.review_flags if f.field_name == "company")
        self.assertEqual(flag.conflicting_value, "Different Labs LLC")
        self.assertTrue(flag.existing_evidence and flag.conflicting_evidence)
        self.assertTrue(result.review_required)
        self.assertFalse(result.unverified_conflicts)

    def test_client_partner_parent_mentions_are_not_employer_reviews(self):
        for text in (
            "Our client is Other Limited.",
            "Client: Other Limited",
            "Parent company: Other Limited",
            "Partner company: Other Limited",
            "About our client:\nOther Limited is a large business.",
        ):
            with self.subTest(text=text):
                result, _ = run_unknown(fixture(text))
                self.assertFalse(result.review_required)
                self.assertFalse(result.unverified_conflicts)

    def test_about_company_is_inspection_not_verified_identity(self):
        result, _ = run_unknown(
            fixture("About:\nOther Limited is a technology business.")
        )
        self.assertEqual(result.fields.company, "Example Labs")
        self.assertFalse(result.review_required)
        self.assertTrue(result.manual_inspection_required)
        self.assertEqual(result.extraction_status, "requires_inspection")
        signal = result.unverified_conflicts[0]
        self.assertFalse(signal.verified)
        self.assertEqual(
            signal.reason_code, "about_company_identity_requires_inspection"
        )
        self.assertNotIn("evidence", signal.model_dump())

    @unittest.skipUnless(SAVED.parent.exists(), "Private verification directory not supplied")
    def test_saved_indeed_findings_are_not_identity_resolution(self):
        row = json.loads((SAVED / "real_indeed/input.json").read_text())
        result, _ = run_unknown(row)
        self.assertEqual(result.fields.company, "VodafoneZiggo")
        self.assertEqual(result.fields.city, "Mumbai")
        self.assertTrue(result.manual_inspection_required)
        self.assertFalse(result.review_required)
        self.assertIn("city", result.diagnostics.deterministic_jd_fields)

    @unittest.skipUnless(SAVED.parent.exists(), "Private verification directory not supplied")
    def test_saved_naukri_country_added_without_model_claim(self):
        row = json.loads((SAVED / "real_naukri/input.json").read_text())
        result, call = run_unknown(row)
        self.assertEqual(result.fields.country, "India")
        self.assertIsNone(result.fields.city)
        self.assertEqual(result.fields.remote_policy, "remote")
        self.assertEqual(result.metrics.accepted_llm_field_count, 0)
        self.assertIn("country", result.diagnostics.deterministic_jd_fields)
        self.assertEqual(call.call_count, 1)
        body = json.loads(call.call_args.args[0]["prompt"].split("\n", 1)[1])
        self.assertEqual(
            next(t["mode"] for t in body["tasks"] if t["id"] == "check_country"),
            "check",
        )

    def test_unsupported_competency_entries_are_not_forced_through_validator(self):
        text = "Behavioural Competencies\nStakeholder Management"
        candidate = RawSkillCandidate(
            value="Stakeholder Management",
            source_path="job_description",
            evidence="Stakeholder Management",
        )
        with self.assertRaisesRegex(CandidateRejected, "skill_not_a_job_requirement"):
            validate_skill(candidate, {"job_description": text})

    def test_llm_region_as_city_is_still_rejected(self):
        for region in ("MH", "Maharashtra"):
            text = "Location: " + region
            candidate = RawFieldCandidate(
                field_name="city",
                value=region,
                source_path="job_description",
                evidence=text,
            )
            with self.assertRaises(CandidateRejected):
                validate_scalar(candidate, {"job_description": text})

    def test_unknown_location_does_not_force_salary_or_skills(self):
        result, _ = run_unknown(unlocated("Work arrangements will be discussed."))
        self.assertIsNone(result.fields.country)
        self.assertIsNone(result.fields.salary_min)
        self.assertIsNone(result.fields.skills)
        self.assertTrue(result.diagnostics.all_unknown_response)


if __name__ == "__main__":
    unittest.main()
