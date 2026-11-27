"""Offline Phase A contract and adapter regressions with synthetic source rows."""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from pydantic import ValidationError

from job_intelligence import (
    FieldEvidence,
    JobExtractionInput,
    JobNormalizationResult,
    StructuredJobFields,
    UnsupportedJobSourceError,
    normalize_job,
)


def job_fixture(platform: str, **overrides) -> dict:
    """Sanitized current shapes; fixtures never use stored JDs or credentials."""
    payloads = {
        "linkedin": {
            "payload": {
                "id": "li-example",
                "companyName": "Example Labs",
                "title": "Data Engineer",
                "location": "Bengaluru, Karnataka, India",
                "employmentType": "Full-time",
                "seniorityLevel": "Mid-Senior level",
                "salary": "",
                "applyUrl": "",
                "descriptionText": "Build reliable data products.",
            }
        },
        "indeed": {
            "payload": {
                "company": "Example Labs",
                "title": "Data Engineer",
                "location": "Bengaluru, Karnataka, India",
                "job_type": "contract",
                "job_level": "senior",
                "is_remote": False,
                "work_from_home_type": None,
                "skills": None,
                "min_amount": None,
                "max_amount": None,
                "currency": None,
                "interval": None,
                "salary_source": None,
                "job_url_direct": None,
            }
        },
        "naukri": {
            "skills": ["SQL", "Python"],
            "jobType": "Full Time, Permanent",
            "wfhType": "office",
            "workModeLabel": "Office",
            "minimumExperience": 3,
            "maximumExperience": 7,
            "experienceText": "3-7 years",
            "referenceCode": "example-ref",
            "contentHash": "example-content-hash",
            "isRepost": True,
            "repostOfId": "example-original",
            "normalized_metadata": {
                "apply_url": "https://careers.example.test/apply/1"
            },
        },
    }
    row = {
        "id": str(UUID(int=1)),
        "source": platform,
        "external_job_id": "example-1",
        "job_url": "https://jobs.example.test/1?tracking=example",
        "canonical_job_url": "https://jobs.example.test/1",
        "job_title": "Data Engineer",
        "company": "Example Labs",
        "location": "Bengaluru, Karnataka, India",
        "job_description": "Build reliable data products. Benefits include travel allowances.",
        "employment_type": None,
        "seniority_level": None,
        "posted_at": "2026-11-01T09:00:00+00:00",
        "raw_source_data": copy.deepcopy(payloads[platform]),
        "is_active": True,
        "first_seen_at": "2026-11-10T09:00:00+00:00",
        "last_seen_at": "2026-11-15T09:00:00+00:00",
    }
    row.update(overrides)
    return row


def salary_fixture(**overrides) -> dict:
    row = job_fixture("indeed")
    row["raw_source_data"]["payload"].update(
        {
            "min_amount": 100000,
            "max_amount": 150000,
            "currency": "USD",
            "interval": "yearly",
            "salary_source": "direct_data",
            **overrides,
        }
    )
    return row


def warnings_for(result, code):
    return [warning for warning in result.warnings if warning.code == code]


class JobIntelligenceAdapterTest(unittest.TestCase):
    def test_linkedin_employment_normalization_and_paths(self):
        row = job_fixture("linkedin", employment_type="Full-time")
        result = normalize_job(row)
        self.assertEqual(result.fields.employment_type, "full_time")
        evidence = [
            item for item in result.evidence if item.field_name == "employment_type"
        ]
        self.assertEqual(
            {item.source_path for item in evidence},
            {
                "employment_type",
                "raw_source_data.payload.employmentType",
            },
        )
        self.assertTrue(
            all(
                item.normalization_rule == "explicit_employment_type_v1"
                for item in evidence
            )
        )

    def test_linkedin_mid_senior_is_unresolved(self):
        result = normalize_job(job_fixture("linkedin"))
        self.assertIsNone(result.fields.seniority)
        self.assertIn("seniority", result.unresolved_fields)
        self.assertFalse(
            any(item.field_name == "seniority" for item in result.evidence)
        )

    def test_ambiguous_raw_seniority_is_not_overruled_by_a_normalized_column(self):
        result = normalize_job(job_fixture("linkedin", seniority_level="Senior"))
        self.assertIsNone(result.fields.seniority)
        self.assertTrue(warnings_for(result, "unreconciled_metadata"))

    def test_missing_linkedin_salary_and_application_url(self):
        result = normalize_job(job_fixture("linkedin"))
        for field in ("salary_min", "salary_max", "currency"):
            self.assertIsNone(getattr(result.fields, field))
        self.assertTrue(warnings_for(result, "missing_application_url"))
        self.assertNotIn("apply_url", result.fields.model_dump())
        self.assertEqual(result.source_metadata["payload"]["applyUrl"], "")

    def test_linkedin_salary_string_remains_unresolved_including_bonuses(self):
        row = job_fixture("linkedin")
        row["raw_source_data"]["payload"]["salary"] = "Salary and bonus up to $150,000"
        result = normalize_job(row)
        self.assertIsNone(result.fields.salary_max)
        self.assertIsNone(result.fields.currency)
        self.assertTrue(warnings_for(result, "salary_metadata_unresolved"))

    def test_indeed_false_remote_flag_is_ambiguous(self):
        result = normalize_job(job_fixture("indeed"))
        self.assertIsNone(result.fields.remote_policy)
        self.assertTrue(warnings_for(result, "remote_false_is_ambiguous"))

    def test_indeed_false_flag_allows_explicit_work_mode(self):
        for mode in ("remote", "hybrid", "onsite"):
            with self.subTest(mode=mode):
                row = job_fixture("indeed")
                row["raw_source_data"]["payload"]["work_from_home_type"] = mode
                result = normalize_job(row)
                self.assertEqual(result.fields.remote_policy, mode)
                self.assertFalse(
                    any(
                        item.source_path.endswith("is_remote")
                        for item in result.evidence
                    )
                )

    def test_indeed_true_remote_flag_is_fallback_and_compatible_with_hybrid(self):
        row = job_fixture("indeed")
        row["raw_source_data"]["payload"]["is_remote"] = True
        self.assertEqual(normalize_job(row).fields.remote_policy, "remote")
        row["raw_source_data"]["payload"]["work_from_home_type"] = "hybrid"
        self.assertEqual(normalize_job(row).fields.remote_policy, "hybrid")

    def test_indeed_onsite_and_true_remote_conflict(self):
        row = job_fixture("indeed")
        row["raw_source_data"]["payload"].update(
            is_remote=True, work_from_home_type="onsite"
        )
        result = normalize_job(row)
        self.assertIsNone(result.fields.remote_policy)
        self.assertTrue(warnings_for(result, "metadata_conflict"))
        self.assertFalse(
            any(item.field_name == "remote_policy" for item in result.evidence)
        )

    def test_indeed_remote_flag_does_not_coerce_text(self):
        row = job_fixture("indeed")
        row["raw_source_data"]["payload"]["is_remote"] = "false"
        result = normalize_job(row)
        self.assertIsNone(result.fields.remote_policy)
        self.assertTrue(warnings_for(result, "invalid_remote_flag"))

    def test_indeed_missing_salary_does_not_use_benefits(self):
        result = normalize_job(
            job_fixture(
                "indeed",
                job_description="Annual bonus of USD 100000 and travel allowance of USD 3000.",
            )
        )
        self.assertIsNone(result.fields.salary_min)
        self.assertIsNone(result.fields.salary_max)
        self.assertIsNone(result.fields.currency)

    def test_naukri_skills_and_per_item_provenance(self):
        row = job_fixture("naukri")
        row["raw_source_data"]["skills"] = [" SQL ", "Python", "sql", "C++", "C#"]
        result = normalize_job(row)
        self.assertEqual(result.fields.skills, ["SQL", "Python", "C++", "C#"])
        evidence = [item for item in result.evidence if item.field_name == "skills"]
        self.assertEqual(len(evidence), 5)
        self.assertEqual(evidence[0].source_path, "raw_source_data.skills[0]")
        self.assertEqual(evidence[0].original_value, " SQL ")
        self.assertEqual(evidence[0].normalized_value, "SQL")
        self.assertEqual(evidence[2].normalized_value, "SQL")

    def test_naukri_office_work_mode(self):
        result = normalize_job(job_fixture("naukri"))
        self.assertEqual(result.fields.remote_policy, "onsite")
        self.assertEqual(
            {
                item.source_path
                for item in result.evidence
                if item.field_name == "remote_policy"
            },
            {
                "raw_source_data.wfhType",
                "raw_source_data.workModeLabel",
            },
        )

    def test_naukri_employment_normalization(self):
        for value in ("fulltime", "Full Time, Permanent"):
            with self.subTest(value=value):
                row = job_fixture("naukri")
                row["raw_source_data"]["jobType"] = value
                self.assertEqual(normalize_job(row).fields.employment_type, "full_time")

    def test_contract_and_internship_are_normalized_without_title_inference(self):
        for value, expected in (("contract", "contract"), ("internship", "intern")):
            row = job_fixture("naukri")
            row["raw_source_data"]["jobType"] = value
            self.assertEqual(normalize_job(row).fields.employment_type, expected)
        row = job_fixture("naukri", job_title="Senior Principal Data Engineer")
        self.assertIsNone(normalize_job(row).fields.seniority)

    def test_naukri_source_only_metadata_is_preserved(self):
        row = job_fixture("naukri")
        result = normalize_job(row)
        self.assertEqual(result.source_metadata, row["raw_source_data"])
        self.assertNotIn("referenceCode", result.fields.model_dump())
        self.assertIsNone(result.fields.seniority)
        self.assertIsNone(result.fields.visa_sponsorship)

    def test_null_optional_input_and_unknown_fields(self):
        row = job_fixture(
            "linkedin",
            company=None,
            location=None,
            job_description=None,
            employment_type=None,
            seniority_level=None,
            posted_at=None,
            raw_source_data=None,
            is_active=None,
            first_seen_at=None,
            last_seen_at=None,
        )
        result = normalize_job(row)
        self.assertEqual(result.fields.title, "Data Engineer")
        self.assertEqual(
            set(result.unresolved_fields),
            set(StructuredJobFields.model_fields) - {"title"},
        )
        self.assertEqual([item.field_name for item in result.evidence], ["title"])

    def test_empty_optional_values_and_missing_skills_are_null(self):
        for source in ("linkedin", "indeed", "naukri"):
            row = job_fixture(
                source, company=" ", location="", employment_type="", raw_source_data={}
            )
            result = normalize_job(row)
            self.assertIsNone(result.fields.company)
            self.assertIsNone(result.fields.skills)
            self.assertIsNone(result.fields.visa_sponsorship)

    def test_explicit_annual_employer_salary_and_evidence(self):
        result = normalize_job(salary_fixture())
        self.assertEqual(result.fields.salary_min, 100000)
        self.assertEqual(result.fields.salary_max, 150000)
        self.assertEqual(result.fields.currency, "USD")
        evidence = next(
            item for item in result.evidence if item.field_name == "salary_min"
        )
        self.assertEqual(evidence.source_path, "raw_source_data.payload.min_amount")
        self.assertEqual(evidence.original_value, 100000)

    def test_unsupported_salary_units_are_not_annualized(self):
        for interval in ("hourly", "monthly", "weekly", "lpa", None):
            with self.subTest(interval=interval):
                result = normalize_job(salary_fixture(interval=interval))
                self.assertIsNone(result.fields.salary_min)
                self.assertIsNone(result.fields.salary_max)
                self.assertTrue(
                    warnings_for(result, "unsupported_compensation_interval")
                )

    def test_estimates_and_unattributed_pay_are_not_employer_salary(self):
        for source in ("estimated", "indeed estimate", "glassdoor", None):
            with self.subTest(salary_source=source):
                result = normalize_job(salary_fixture(salary_source=source))
                self.assertIsNone(result.fields.salary_min)
                self.assertIsNone(result.fields.currency)
                self.assertTrue(warnings_for(result, "untrusted_compensation_source"))

    def test_invalid_salary_metadata_bounds_are_reported(self):
        result = normalize_job(salary_fixture(min_amount=150000, max_amount=100000))
        self.assertIsNone(result.fields.salary_min)
        self.assertIsNone(result.fields.salary_max)
        self.assertTrue(warnings_for(result, "invalid_salary_bounds"))

    def test_invalid_salary_bound_is_independent_of_other_bound(self):
        result = normalize_job(salary_fixture(min_amount=-1, max_amount=150000))
        self.assertIsNone(result.fields.salary_min)
        self.assertEqual(result.fields.salary_max, 150000)
        self.assertIn("salary_min", result.unresolved_fields)

    def test_currency_is_explicit_and_not_inferred_from_country_or_dollar(self):
        for currency in ("$", None):
            result = normalize_job(salary_fixture(currency=currency))
            self.assertIsNone(result.fields.currency)
        result = normalize_job(salary_fixture(currency="inr"))
        self.assertEqual(result.fields.currency, "INR")

    def test_conflicting_columns_and_metadata_leave_fields_unresolved(self):
        row = job_fixture(
            "linkedin", employment_type="contract", company="Different Employer"
        )
        result = normalize_job(row)
        self.assertIsNone(result.fields.company)
        self.assertIsNone(result.fields.employment_type)
        conflicts = warnings_for(result, "metadata_conflict")
        self.assertEqual(
            {field for warning in conflicts for field in warning.fields},
            {"company", "employment_type"},
        )
        self.assertEqual(
            next(w for w in conflicts if "company" in w.fields).source_values[
                "company"
            ],
            "Different Employer",
        )

    def test_equivalent_metadata_preserves_column_spelling(self):
        row = job_fixture("linkedin")
        row["raw_source_data"]["payload"]["companyName"] = "EXAMPLE LABS"
        result = normalize_job(row)
        self.assertEqual(result.fields.company, "Example Labs")
        evidence = [item for item in result.evidence if item.field_name == "company"]
        self.assertEqual(len(evidence), 2)
        self.assertEqual(evidence[1].original_value, "EXAMPLE LABS")

    def test_conflicting_naukri_work_modes_are_unresolved(self):
        row = job_fixture("naukri")
        row["raw_source_data"]["workModeLabel"] = "Remote"
        result = normalize_job(row)
        self.assertIsNone(result.fields.remote_policy)
        self.assertTrue(warnings_for(result, "metadata_conflict"))

    def test_multilocation_is_retained_and_not_silently_reduced(self):
        for location in (
            "Bengaluru / Pune, India",
            "Bengaluru, Pune, India",
            "London, UK; Bengaluru, India",
        ):
            row = job_fixture("linkedin", location=location)
            row["raw_source_data"]["payload"]["location"] = location
            result = normalize_job(row)
            self.assertIsNone(result.fields.city)
            self.assertIsNone(result.fields.country)
            self.assertTrue(warnings_for(result, "ambiguous_location"))
            self.assertIn(
                location,
                warnings_for(result, "ambiguous_location")[0].source_values.values(),
            )

    def test_location_objects_and_country_aliases_reconcile(self):
        row = job_fixture("indeed")
        row["raw_source_data"]["payload"]["location"] = {
            "city": "Bengaluru",
            "country": "IN",
        }
        result = normalize_job(row)
        self.assertEqual(
            (result.fields.city, result.fields.country), ("Bengaluru", "India")
        )

    def test_location_does_not_use_headquarters_or_guess_city_country(self):
        row = job_fixture("linkedin", location=None)
        row["raw_source_data"]["payload"].update(
            location=None, companyHeadquarters="London, UK"
        )
        result = normalize_job(row)
        self.assertIsNone(result.fields.city)
        self.assertIsNone(result.fields.country)

    def test_posted_date_never_uses_first_seen(self):
        row = job_fixture("linkedin", posted_at=None)
        self.assertIsNone(normalize_job(row).fields.posted_date)
        row["posted_at"] = "2026-11-01T23:30:00-05:00"
        result = normalize_job(row)
        self.assertEqual(result.fields.posted_date, date(2026, 11, 1))
        evidence = next(
            item for item in result.evidence if item.field_name == "posted_date"
        )
        self.assertEqual(evidence.source_path, "posted_at")
        self.assertEqual(evidence.original_value, row["posted_at"])

    def test_unsupported_source_and_case_insensitive_dispatch(self):
        row = job_fixture("linkedin")
        row["source"] = "monster"
        with self.assertRaises(UnsupportedJobSourceError):
            normalize_job(row)
        row["source"] = " LinkedIn "
        self.assertEqual(normalize_job(row).source, "linkedin")

    def test_input_is_not_mutated_and_returned_metadata_is_independent(self):
        row = job_fixture("naukri")
        original = copy.deepcopy(row)
        result = normalize_job(row)
        self.assertEqual(row, original)
        result.source_metadata["skills"].append("Rust")
        self.assertEqual(row, original)
        model = JobExtractionInput.model_validate(row)
        snapshot = model.model_dump(mode="python")
        normalize_job(model)
        self.assertEqual(model.model_dump(mode="python"), snapshot)

    def test_normalizer_makes_no_external_calls_or_credential_access(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch(
                "httpx.HTTPTransport.handle_request",
                side_effect=AssertionError("network forbidden"),
            ),
            patch(
                "requests.sessions.Session.request",
                side_effect=AssertionError("network forbidden"),
            ),
        ):
            for source in ("linkedin", "indeed", "naukri"):
                self.assertEqual(normalize_job(job_fixture(source)).source, source)

    def test_annual_salary_evidence_includes_units_and_attribution(self):
        result = normalize_job(salary_fixture())
        for field in ("salary_min", "salary_max"):
            item = next(item for item in result.evidence if item.field_name == field)
            self.assertEqual(
                item.supporting_values,
                {
                    "raw_source_data.payload.interval": "yearly",
                    "raw_source_data.payload.salary_source": "direct_data",
                },
            )

    def test_structured_multicity_is_not_accepted_as_one_city(self):
        row = job_fixture("indeed", location=None)
        row["raw_source_data"]["payload"]["location"] = {
            "city": "Bengaluru, Pune",
            "country": "India",
        }
        result = normalize_job(row)
        self.assertIsNone(result.fields.city)
        self.assertTrue(warnings_for(result, "ambiguous_location"))

    def test_city_region_country_and_explicit_location_work_mode(self):
        row = job_fixture("linkedin", location="New York, NY, USA (Hybrid)")
        row["raw_source_data"]["payload"]["location"] = row["location"]
        result = normalize_job(row)
        self.assertEqual(result.fields.city, "New York")
        self.assertEqual(result.fields.country, "United States")
        self.assertEqual(result.fields.remote_policy, "hybrid")

    def test_naukri_uses_root_metadata_instead_of_archived_payload_shape(self):
        row = job_fixture("naukri")
        row["raw_source_data"].pop("skills")
        row["raw_source_data"]["payload"] = {"skills": ["Invented skill"]}
        self.assertIsNone(normalize_job(row).fields.skills)

    def test_malformed_payload_is_reported_without_losing_trusted_columns(self):
        row = job_fixture("indeed", raw_source_data={"payload": ["invalid shape"]})
        result = normalize_job(row)
        self.assertEqual(result.fields.company, "Example Labs")
        self.assertTrue(warnings_for(result, "invalid_source_payload"))


class JobIntelligenceSchemaTest(unittest.TestCase):
    def test_all_adapter_evidence_paths_resolve_to_actual_source_values(self):
        for row in (
            job_fixture("linkedin"),
            salary_fixture(),
            job_fixture("naukri"),
        ):
            result = normalize_job(row)
            for evidence in result.evidence:
                with self.subTest(source=row["source"], path=evidence.source_path):
                    value = row
                    for part in (
                        evidence.source_path.replace("[", ".")
                        .replace("]", "")
                        .split(".")
                    ):
                        value = (
                            value[int(part)] if isinstance(value, list) else value[part]
                        )
                    self.assertEqual(value, evidence.original_value)
                    self.assertIn(
                        evidence.extraction_method, {"direct", "deterministic"}
                    )
                    for path, supporting_value in evidence.supporting_values.items():
                        value = row
                        for part in path.split("."):
                            value = value[part]
                        self.assertEqual(value, supporting_value)

    def test_invalid_input_types_are_not_coerced(self):
        invalid = {
            "id": 42,
            "source": 1,
            "external_job_id": 1,
            "job_url": 5,
            "canonical_job_url": True,
            "job_title": [],
            "company": {},
            "location": ["India"],
            "job_description": False,
            "employment_type": 1,
            "seniority_level": 7,
            "posted_at": 1700000000,
            "is_active": "false",
            "first_seen_at": 1700000000,
            "last_seen_at": True,
            "raw_source_data": [],
        }
        for field, value in invalid.items():
            with self.subTest(field=field), self.assertRaises(ValidationError):
                JobExtractionInput.model_validate(
                    job_fixture("linkedin", **{field: value})
                )

    def test_required_identifiers_cannot_be_blank_or_missing(self):
        for field in ("id", "source", "job_url", "canonical_job_url", "job_title"):
            with self.subTest(field=field):
                row = job_fixture("linkedin", **{field: "   "})
                with self.assertRaises(ValidationError):
                    JobExtractionInput.model_validate(row)
                row.pop(field)
                with self.assertRaises(ValidationError):
                    JobExtractionInput.model_validate(row)

    def test_extra_database_columns_are_accepted_but_extra_output_fields_are_rejected(
        self,
    ):
        row = job_fixture("linkedin", canonical_job_id=None, structured_extraction=None)
        JobExtractionInput.model_validate(row)
        with self.assertRaises(ValidationError):
            StructuredJobFields(apply_url="https://example.test/apply")

    def test_salary_bounds_each_validate_independently_and_in_order(self):
        for values in (
            {"salary_min": -1},
            {"salary_max": -1},
            {"salary_min": 200, "salary_max": 100},
            {"salary_min": True},
            {"salary_max": "100"},
            {"salary_min": float("inf")},
            {"salary_max": float("nan")},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                StructuredJobFields(**values)
        self.assertEqual(StructuredJobFields(salary_min=0).salary_min, 0)

    def test_empty_output_text_skills_and_invalid_booleans_are_rejected(self):
        for values in (
            {"company": " "},
            {"title": ""},
            {"skills": []},
            {"skills": [" "]},
            {"skills": [1]},
            {"visa_sponsorship": "false"},
            {"posted_date": 1},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                StructuredJobFields(**values)

    def test_result_requires_matching_provenance_for_every_non_null_field(self):
        result = normalize_job(job_fixture("linkedin"))
        data = result.model_dump(mode="python")
        data["evidence"] = [e for e in data["evidence"] if e["field_name"] != "title"]
        with self.assertRaises(ValidationError):
            JobNormalizationResult.model_validate(data)
        data = result.model_dump(mode="python")
        data["evidence"][0]["normalized_value"] = "Invented Company"
        with self.assertRaises(ValidationError):
            JobNormalizationResult.model_validate(data)

    def test_result_rejects_unknown_field_evidence_or_wrong_unresolved_names(self):
        result = normalize_job(job_fixture("linkedin"))
        data = result.model_dump(mode="python")
        evidence = copy.deepcopy(data["evidence"][0])
        evidence["field_name"] = "visa_sponsorship"
        data["evidence"].append(evidence)
        with self.assertRaises(ValidationError):
            JobNormalizationResult.model_validate(data)
        data = result.model_dump(mode="python")
        data["unresolved_fields"] = []
        with self.assertRaises(ValidationError):
            JobNormalizationResult.model_validate(data)

    def test_every_skill_needs_evidence(self):
        result = normalize_job(job_fixture("naukri"))
        data = result.model_dump(mode="python")
        data["evidence"] = [
            e for e in data["evidence"] if e["normalized_value"] != "Python"
        ]
        with self.assertRaises(ValidationError):
            JobNormalizationResult.model_validate(data)

    def test_jd_evidence_requires_exact_source_snippet_and_offsets(self):
        source = "Requirements: SQL is required."
        start = source.index("SQL")
        values = {
            "field_name": "skills",
            "extraction_method": "llm",
            "source_platform": "linkedin",
            "original_value": source,
            "normalized_value": "SQL",
            "source_path": "job_description",
            "source_snippet": "SQL",
            "start_pos": start,
            "end_pos": start + 3,
        }
        FieldEvidence(**values)
        for changes in (
            {"source_snippet": "Python"},
            {"end_pos": start},
            {"start_pos": None},
            {"start_pos": start + 1},
            {"start_pos": None, "end_pos": None, "source_snippet": None},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                FieldEvidence(**{**values, **changes})

    def test_deterministic_evidence_needs_rule_and_direct_values_cannot_change(self):
        evidence = {
            "field_name": "company",
            "source_platform": "linkedin",
            "source_path": "company",
            "original_value": "ACME",
            "normalized_value": "Acme",
        }
        with self.assertRaises(ValidationError):
            FieldEvidence(**evidence, extraction_method="deterministic")
        with self.assertRaises(ValidationError):
            FieldEvidence(**evidence, extraction_method="direct")

    def test_evidence_offsets_cannot_extend_beyond_original_source(self):
        with self.assertRaises(ValidationError):
            FieldEvidence(
                field_name="skills",
                extraction_method="llm",
                source_platform="linkedin",
                source_path="job_description",
                original_value="SQL",
                normalized_value="SQL",
                source_snippet="SQL",
                start_pos=0,
                end_pos=100,
            )

    def test_empty_original_containers_cannot_support_resolved_values(self):
        for original in ([], {}):
            with self.subTest(original=original), self.assertRaises(ValidationError):
                FieldEvidence(
                    field_name="skills",
                    extraction_method="deterministic",
                    source_platform="naukri",
                    source_path="raw_source_data.skills",
                    original_value=original,
                    normalized_value="SQL",
                    normalization_rule="explicit_skills_v1",
                )

    def test_package_imports_in_fresh_process_without_credentials_or_application(self):
        script = (
            "import sys; "
            f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
            "import job_intelligence; "
            "assert 'main' not in sys.modules; "
            "assert 'dotenv' not in sys.modules; "
            "assert 'langextract' not in sys.modules; "
            "assert 'httpx' not in sys.modules; "
            "assert 'requests' not in sys.modules"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", script],
            env={},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_non_json_source_values_and_non_finite_metadata_are_rejected(self):
        for raw in (
            {"value": object()},
            {"value": float("nan")},
            {"value": float("inf")},
        ):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                JobExtractionInput.model_validate(
                    job_fixture("indeed", raw_source_data=raw)
                )

    def test_datetime_input_and_json_roundtrip(self):
        row = job_fixture(
            "naukri", posted_at=datetime(2026, 11, 1, tzinfo=timezone.utc)
        )
        result = normalize_job(JobExtractionInput.model_validate(row))
        self.assertEqual(result.fields.posted_date, date(2026, 11, 1))
        self.assertEqual(
            JobNormalizationResult.model_validate_json(result.model_dump_json()), result
        )


if __name__ == "__main__":
    unittest.main()
