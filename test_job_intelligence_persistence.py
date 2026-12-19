"""Phase C offline tests: no database or live model inference is permitted."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from job_intelligence.cache import (
    ExtractionConfiguration,
    ModelIdentity,
    build_fingerprint,
    cache_reuse_eligibility,
    canonical_json,
    current_versions,
    generation_settings,
    lookup_cached_extraction,
    make_stored_extraction,
    persistence_eligibility,
)
from job_intelligence.processing import process_job
from job_intelligence.repository import (
    FETCH_EXISTING_QUERY,
    FETCH_JOB_QUERY,
    SAVE_EXTRACTION_MUTATION,
    SOURCE_FIELDS,
    JobRepository,
    RepositoryError,
    jsonb_snapshot_pattern,
    persistence_guard,
)
from job_intelligence.schemas import JobExtractionResult
from job_intelligence_preview import main as cli

SAVED = Path(__file__).parent / "verification/job-intelligence-phase-b-2"
DIGEST = "6488c96fa5faab64bb65cbd30d4289e20e6130ef535a93ef9a49f42eda893ea7"
CONFIG = ExtractionConfiguration(ModelIdentity(name="qwen3.5:9b", digest=DIGEST))


def load_case(name="01_linkedin_positive"):
    if not SAVED.parent.exists():
        raise unittest.SkipTest("Private verification directory not supplied")
    folder = SAVED / name
    row = json.loads((folder / "input.json").read_text())
    result = JobExtractionResult.model_validate_json(
        (folder / "result.json").read_text()
    )
    return row, result


def raw_response():
    return json.loads(
        (SAVED / "01_linkedin_positive/raw-ollama-response.json").read_text()
    )


def replay_provider(payload):
    response = raw_response()
    content = json.loads(response["response"])
    request = json.loads(payload["prompt"].split("\n", 1)[1])
    content["tasks"] = {
        t["id"]: content["tasks"].get(t["id"], {"disposition": "not_found"})
        for t in request["tasks"]
    }
    response["response"] = json.dumps(content)
    return response


class MockHasura:
    """A mock CAS evaluator; it does NOT verify PostgreSQL/Hasura behavior."""

    def __init__(self, row=None, stored=None, stored_hash=None):
        if row is None:
            row, _ = load_case()
        self.state = {key: copy.deepcopy(row.get(key)) for key in SOURCE_FIELDS}
        self.state.update(
            structured_extraction=copy.deepcopy(stored),
            extraction_input_hash=stored_hash,
            canonical_job_id=str(uuid4()),
        )
        self.calls = []
        self.before_update = None
        self.mutation_response = None

    def __call__(self, operation, variables):
        self.calls.append((operation, copy.deepcopy(variables)))
        if operation in (FETCH_JOB_QUERY, FETCH_EXISTING_QUERY):
            if variables["job_id"] != self.state["id"]:
                return {"jobs": []}
            fields = (
                (*SOURCE_FIELDS, "structured_extraction", "extraction_input_hash")
                if operation == FETCH_JOB_QUERY
                else ("id", "structured_extraction", "extraction_input_hash")
            )
            return {"jobs": [{key: copy.deepcopy(self.state[key]) for key in fields}]}
        if operation != SAVE_EXTRACTION_MUTATION:
            raise AssertionError("Unexpected operation")
        if self.before_update:
            self.before_update(self.state)
        if self.mutation_response is not None:
            return copy.deepcopy(self.mutation_response)
        for clause in variables["guard"]["_and"]:
            name, predicate = next(iter(clause.items()))
            actual = self.state[name]
            if "_is_null" in predicate:
                same = actual is None
            elif "_eq" in predicate:
                same = actual == predicate["_eq"]
            else:
                same = bool(
                    re.fullmatch(
                        predicate["_cast"]["String"]["_regex"],
                        json.dumps(actual, ensure_ascii=False, sort_keys=True),
                    )
                )
            if not same:
                return {"update_jobs": {"affected_rows": 0, "returning": []}}
        self.state["structured_extraction"] = copy.deepcopy(variables["result"])
        self.state["extraction_input_hash"] = variables["fingerprint"]
        return {
            "update_jobs": {
                "affected_rows": 1,
                "returning": [
                    {
                        "id": self.state["id"],
                        "extraction_input_hash": self.state["extraction_input_hash"],
                        "structured_extraction": copy.deepcopy(
                            self.state["structured_extraction"]
                        ),
                    }
                ],
            }
        }

    @property
    def mutations(self):
        return [call for call in self.calls if call[0] == SAVE_EXTRACTION_MUTATION]


class PersistenceTest(unittest.TestCase):
    def test_protected_values_cannot_be_changed_in_self_consistent_cache(self):
        data = self.result.model_dump(mode="json")
        data["fields"]["company"] = "Different Employer"
        for evidence in data["evidence"]:
            if evidence["field_name"] == "company":
                evidence.update(
                    normalized_value="Different Employer",
                    extraction_method="deterministic",
                    normalization_rule="forged_rule",
                )
        self.assertIn(
            "protected_deterministic_value_changed",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def test_reported_unknown_task_dispositions_cannot_be_hidden_by_diagnostic(self):
        data = self.result.model_dump(mode="json")
        data["diagnostics"]["task_accounting"]["dispositions"] = {
            key: "not_found"
            for key in data["diagnostics"]["task_accounting"]["requested"]
        }
        data["diagnostics"]["all_unknown_response"] = False
        self.assertIn(
            "all_unknown_response",
            cache_reuse_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def test_invalid_source_enum_is_blocked_even_with_other_useful_fields(self):
        data = self.result.model_dump(mode="json")
        data["diagnostics"]["candidates"].append(
            {
                "kind": "field",
                "candidate": {
                    "value": "remote",
                    "source_id": "INVALID",
                    "quote": "remote",
                },
                "status": "rejected",
                "fields": ["remote_policy"],
                "reason_code": "unsupported_source_id",
            }
        )
        self.assertIn(
            "response_contract_invalid",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def test_historical_call_count_must_match_normal_inference(self):
        data = self.result.model_dump(mode="json")
        data["metrics"]["model_calls"] = 0
        self.assertIn(
            "historical_model_call_count_invalid",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def setUp(self):
        self.row, self.result = load_case()
        self.fingerprint = build_fingerprint(self.row, CONFIG)
        self.stored = make_stored_extraction(
            self.result, self.row, CONFIG, self.fingerprint
        )

    def process(self, backend=None, **options):
        backend = backend or MockHasura()
        provider = Mock(side_effect=replay_provider)
        result = process_job(
            self.row["id"],
            repository=JobRepository(backend),
            ollama_call=provider,
            configuration=CONFIG,
            **options,
        )
        return result, backend, provider

    def test_complete_source_projection_and_parameterized_job_id(self):
        backend = MockHasura()
        snapshot = JobRepository(backend).fetch_job_for_extraction(self.row["id"])
        self.assertEqual(set(snapshot.source), set(SOURCE_FIELDS))
        self.assertEqual(backend.calls[0][1], {"job_id": self.row["id"]})
        self.assertIn("$job_id: uuid!", backend.calls[0][0])
        self.assertNotIn(self.row["id"], backend.calls[0][0])
        self.assertNotIn("canonical_job_id", snapshot.source)
        self.assertNotIn("structured_extraction", snapshot.source)
        self.assertNotIn("extraction_input_hash", snapshot.source)

    def test_existing_extraction_query_uses_inner_data_contract(self):
        backend = MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest)
        existing = JobRepository(backend).fetch_existing_extraction(self.row["id"])
        self.assertEqual(existing.structured_extraction, self.stored)
        self.assertEqual(backend.calls[0][0], FETCH_EXISTING_QUERY)

    def test_outer_data_envelope_is_not_silently_unwrapped_twice(self):
        for response in (
            {"data": {"jobs": []}},
            {"errors": [{"message": "bad"}]},
            None,
            [],
            {"jobs": None},
        ):
            with self.subTest(response=response), self.assertRaises(RepositoryError):
                JobRepository(Mock(return_value=response)).fetch_job_for_extraction(
                    self.row["id"]
                )

    def test_missing_job_and_duplicate_rows_fail_closed(self):
        for response, code in (
            ({"jobs": []}, "job_not_found"),
            ({"jobs": [{}, {}]}, "graphql_single_row_required"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(RepositoryError, code):
                JobRepository(Mock(return_value=response)).fetch_job_for_extraction(
                    self.row["id"]
                )

    def test_missing_nullable_projected_column_is_schema_error(self):
        backend = MockHasura()
        response = backend(FETCH_JOB_QUERY, {"job_id": self.row["id"]})
        del response["jobs"][0]["posted_at"]
        with self.assertRaisesRegex(RepositoryError, "graphql_projection_incomplete"):
            JobRepository(Mock(return_value=response)).fetch_job_for_extraction(
                self.row["id"]
            )

    def test_wrong_row_identity_and_invalid_input_shapes_rejected(self):
        for change in (
            {"id": str(uuid4())},
            {"source": "unsupported"},
            {"job_title": 4},
            {"raw_source_data": []},
            {"extraction_input_hash": True},
        ):
            with self.subTest(change=change):
                backend = MockHasura()
                backend.state.update(change)
                response = {
                    "jobs": [
                        {
                            k: backend.state[k]
                            for k in (
                                *SOURCE_FIELDS,
                                "structured_extraction",
                                "extraction_input_hash",
                            )
                        }
                    ]
                }
                with self.assertRaises(RepositoryError):
                    JobRepository(Mock(return_value=response)).fetch_job_for_extraction(
                        self.row["id"]
                    )

    def test_corrupted_cached_payload_does_not_corrupt_source_projection(self):
        backend = MockHasura(stored="broken cached object", stored_hash="not-a-hash")
        snapshot = JobRepository(backend).fetch_job_for_extraction(self.row["id"])
        self.assertEqual(
            snapshot.source["job_description"], self.row["job_description"]
        )
        self.assertFalse(
            lookup_cached_extraction(
                snapshot.source,
                snapshot.structured_extraction,
                snapshot.extraction_input_hash,
                CONFIG,
            ).hit
        )

    def test_fingerprint_is_stable_under_object_key_order(self):
        reordered = json.loads(json.dumps(self.row, sort_keys=True))
        self.assertEqual(build_fingerprint(reordered, CONFIG), self.fingerprint)
        self.assertRegex(self.fingerprint.digest, r"^[a-f0-9]{64}$")

    def test_relevant_input_fields_invalidate_fingerprint(self):
        changes = {
            "id": str(uuid4()),
            "source": "indeed",
            "job_description": self.row["job_description"] + " ",
            "job_title": "Different Title",
            "company": "Different Employer",
            "location": "Mumbai, Maharashtra, India",
            "employment_type": "Contract",
            "seniority_level": "Senior",
            "posted_at": "2026-11-16T01:02:03+00:00",
            "external_job_id": "changed-id",
            "job_url": "https://example.test/new",
            "canonical_job_url": "https://example.test/canonical",
        }
        for key, value in changes.items():
            with self.subTest(key=key):
                row = copy.deepcopy(self.row)
                row[key] = value
                self.assertNotEqual(
                    build_fingerprint(row, CONFIG).digest, self.fingerprint.digest
                )

    def test_raw_metadata_and_retained_scrape_timestamps_invalidate(self):
        for key, value in (
            ("skills", ["New skill"]),
            ("scrapedAt", "2026-11-16T01:00:00Z"),
        ):
            with self.subTest(key=key):
                row = copy.deepcopy(self.row)
                row["raw_source_data"][key] = value
                self.assertNotEqual(
                    build_fingerprint(row, CONFIG).digest, self.fingerprint.digest
                )

    def test_unused_top_level_operational_metadata_is_excluded(self):
        row = copy.deepcopy(self.row)
        row.update(
            is_active=False,
            first_seen_at="2020-01-01T00:00:00Z",
            last_seen_at="2026-11-16T00:00:00Z",
            updated_at="anything",
            canonical_job_id=str(uuid4()),
            structured_extraction={"changed": True},
            extraction_input_hash="changed",
        )
        self.assertEqual(build_fingerprint(row, CONFIG), self.fingerprint)

    def test_exact_jd_and_raw_numeric_types_are_not_normalized_away(self):
        for original, modified in (
            ("A & B", "A &amp; B"),
            ("A B", "A  B"),
            ("Line\nTwo", "Line Two"),
        ):
            a = copy.deepcopy(self.row)
            b = copy.deepcopy(self.row)
            a["job_description"] = original
            b["job_description"] = modified
            self.assertNotEqual(
                build_fingerprint(a, CONFIG).digest, build_fingerprint(b, CONFIG).digest
            )
        a = copy.deepcopy(self.row)
        b = copy.deepcopy(self.row)
        a["raw_source_data"]["number"] = 1
        b["raw_source_data"]["number"] = 1.0
        self.assertNotEqual(
            build_fingerprint(a, CONFIG).digest, build_fingerprint(b, CONFIG).digest
        )

    def test_posted_timestamp_original_representation_is_hashed(self):
        a = copy.deepcopy(self.row)
        b = copy.deepcopy(self.row)
        a["posted_at"] = "2026-11-16T00:00:00Z"
        b["posted_at"] = "2026-11-16T00:00:00+00:00"
        self.assertNotEqual(
            build_fingerprint(a, CONFIG).digest, build_fingerprint(b, CONFIG).digest
        )

    def test_versions_model_identity_and_generation_change_fingerprint(self):
        configurations = [
            replace(
                CONFIG, model=ModelIdentity(name=CONFIG.model.name, digest="b" * 64)
            ),
            replace(CONFIG, model=ModelIdentity(name="different-model", digest=DIGEST)),
        ]
        for key in current_versions():
            versions = current_versions()
            versions[key] += "_changed"
            configurations.append(replace(CONFIG, versions=versions))
        generation = generation_settings(CONFIG.model.name)
        generation["options"]["seed"] = 999
        configurations.append(replace(CONFIG, generation=generation))
        for config in configurations:
            with self.subTest(configuration=config):
                self.assertNotEqual(
                    build_fingerprint(self.row, config).digest, self.fingerprint.digest
                )
                self.assertFalse(
                    lookup_cached_extraction(
                        self.row, self.stored, self.fingerprint.digest, config
                    ).hit
                )

    def test_immutable_deployment_revision_is_supported(self):
        config = ExtractionConfiguration(
            ModelIdentity(
                name=CONFIG.model.name,
                deployment_fingerprint="pinned-deployment-2026-11-16",
            )
        )
        self.assertTrue(persistence_eligibility(self.result, self.row, config).allowed)
        self.assertNotEqual(
            build_fingerprint(self.row, config).digest, self.fingerprint.digest
        )

    def test_tag_only_identity_disables_trusted_cache_and_save(self):
        config = ExtractionConfiguration(ModelIdentity(name=CONFIG.model.name))
        self.assertEqual(
            lookup_cached_extraction(
                self.row, self.stored, self.fingerprint.digest, config
            ).reason_codes,
            ("immutable_model_identity_missing",),
        )
        self.assertIn(
            "immutable_model_identity_missing",
            persistence_eligibility(self.result, self.row, config).reason_codes,
        )

    def test_valid_cache_hit_uses_zero_current_model_calls(self):
        outcome, backend, provider = self.process(
            MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest)
        )
        self.assertTrue(outcome.cache_hit)
        provider.assert_not_called()
        self.assertEqual(outcome.current_invocation["model_calls"], 0)
        self.assertEqual(outcome.result.metrics.model_calls, 1)
        self.assertEqual(outcome.current_invocation["result_origin"], "cache")
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(outcome.persistence.status, "preview_only")

    def test_cached_result_return_is_deeply_independent(self):
        original = copy.deepcopy(self.stored)
        lookup = lookup_cached_extraction(
            self.row, self.stored, self.fingerprint.digest, CONFIG
        )
        lookup.result.fields.skills.append("MUTATION")
        self.assertEqual(self.stored, original)
        again = lookup_cached_extraction(
            self.row, self.stored, self.fingerprint.digest, CONFIG
        )
        self.assertNotIn("MUTATION", again.result.fields.skills)

    def test_forced_refresh_bypasses_cache_but_calls_model_only_once(self):
        outcome, backend, provider = self.process(
            MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest),
            force_refresh=True,
        )
        self.assertFalse(outcome.cache_hit)
        self.assertEqual(outcome.cache_miss_reasons, ("forced_refresh",))
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(outcome.current_invocation["model_calls"], 1)
        self.assertFalse(backend.mutations)

    def test_corrupt_stored_records_are_cache_misses(self):
        cases = [None, {}, "bad", [], {"result": {}}, copy.deepcopy(self.stored)]
        cases[-1]["result"]["fields"]["extra"] = "not allowed"
        for stored in cases:
            with self.subTest(stored_type=type(stored).__name__):
                self.assertFalse(
                    lookup_cached_extraction(
                        self.row, stored, self.fingerprint.digest, CONFIG
                    ).hit
                )

    def test_nonfinite_or_incompatible_envelope_is_miss(self):
        for key, value in (
            ("storage_version", "future"),
            ("fingerprint_version", "future"),
            ("input_fingerprint", "0" * 64),
        ):
            stored = copy.deepcopy(self.stored)
            stored[key] = value
            self.assertFalse(
                lookup_cached_extraction(
                    self.row, stored, self.fingerprint.digest, CONFIG
                ).hit
            )
        stored = copy.deepcopy(self.stored)
        stored["configuration"]["bad"] = float("nan")
        self.assertFalse(
            lookup_cached_extraction(
                self.row, stored, self.fingerprint.digest, CONFIG
            ).hit
        )

    def test_cached_job_version_and_model_mismatches_are_misses(self):
        for field, value in (("job_id", str(uuid4())),):
            stored = copy.deepcopy(self.stored)
            stored["result"][field] = value
            self.assertFalse(
                lookup_cached_extraction(
                    self.row, stored, self.fingerprint.digest, CONFIG
                ).hit
            )
        for key, value in (("schema_version", "old"), ("model_name", "other")):
            stored = copy.deepcopy(self.stored)
            stored["result"]["metadata"][key] = value
            self.assertFalse(
                lookup_cached_extraction(
                    self.row, stored, self.fingerprint.digest, CONFIG
                ).hit
            )

    def test_unknown_fields_are_preserved_not_interpreted_as_negatives(self):
        lookup = lookup_cached_extraction(
            self.row, self.stored, self.fingerprint.digest, CONFIG
        )
        self.assertTrue(lookup.hit)
        self.assertIsNone(lookup.result.fields.seniority)
        self.assertIsNone(lookup.result.fields.posted_date)
        self.assertFalse(lookup.result.fields.visa_sponsorship)
        self.assertIn("seniority", lookup.result.unresolved_fields)

    def test_all_unknown_and_empty_results_are_blocked_for_default_cache(self):
        for case in (
            "02_indeed_semantic_traps",
            "05_information_poor",
            "real_linkedin",
            "real_naukri",
        ):
            row, result = load_case(case)
            with self.subTest(case=case):
                decision = cache_reuse_eligibility(result, row, CONFIG)
                self.assertFalse(decision.allowed)
                self.assertIn("empty_useful_content", decision.reason_codes)
                if case in ("02_indeed_semantic_traps", "05_information_poor"):
                    self.assertIn("all_unknown_response", decision.reason_codes)

    def test_verified_review_and_manual_inspection_are_blocked(self):
        for case, reason in (
            ("03_naukri_contradiction", "verified_review_required"),
            ("real_indeed", "manual_inspection_required"),
        ):
            row, result = load_case(case)
            self.assertIn(
                reason, persistence_eligibility(result, row, CONFIG).reason_codes
            )

    def test_failed_provider_response_contract_and_partial_tasks_blocked(self):
        changes = [
            ("inference_status", "failed"),
            ("inference_status", "incomplete"),
            ("inference_status", "parse_failed"),
        ]
        for key, value in changes:
            data = self.result.model_dump(mode="json")
            data[key] = value
            data["extraction_status"] = "incomplete"
            self.assertFalse(persistence_eligibility(data, self.row, CONFIG).allowed)
        for change in ("provider", "schema", "tasks"):
            data = self.result.model_dump(mode="json")
            if change == "provider":
                data["diagnostics"]["provider_completed"] = False
            elif change == "schema":
                data["diagnostics"]["response_schema_status"] = "invalid"
            else:
                data["diagnostics"]["task_accounting"]["status"] = "incomplete"
                data["extraction_status"] = "incomplete"
            self.assertFalse(persistence_eligibility(data, self.row, CONFIG).allowed)

    def test_context_skip_and_forged_deterministic_skip_blocked(self):
        data = self.result.model_dump(mode="json")
        data.update(inference_status="skipped", extraction_status="incomplete")
        data["diagnostics"]["skip_reason"] = "context_budget_exceeded"
        self.assertIn(
            "context_limit_skip",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )
        data["extraction_status"] = "inference_skipped"
        data["diagnostics"]["skip_reason"] = "no_meaningful_tasks"
        self.assertIn(
            "necessary_inference_skipped",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def test_self_consistent_fabricated_evidence_is_not_trusted(self):
        data = self.result.model_dump(mode="json")
        evidence = next(
            e for e in data["evidence"] if e["field_name"] == "remote_policy"
        )
        evidence.update(
            original_value="This is a fully remote position.",
            source_snippet="This is a fully remote position.",
            start_pos=0,
            end_pos=32,
        )
        # Pydantic may reject the interval first; either contract or input
        # provenance mismatch must prevent persistence.
        self.assertFalse(persistence_eligibility(data, self.row, CONFIG).allowed)

    def test_source_registry_alias_or_retained_metadata_tamper_blocked(self):
        for kind in ("registry", "metadata"):
            data = self.result.model_dump(mode="json")
            if kind == "registry":
                data["diagnostics"]["source_registry"][0]["text"] = "forged"
            else:
                data["source_metadata"]["forged"] = "value"
            self.assertIn(
                "evidence_input_mismatch",
                persistence_eligibility(data, self.row, CONFIG).reason_codes,
            )

    def test_claimed_complete_accounting_must_match_actual_plan(self):
        data = self.result.model_dump(mode="json")
        data["diagnostics"]["task_accounting"]["received"].pop()
        self.assertIn(
            "task_accounting_incomplete",
            persistence_eligibility(data, self.row, CONFIG).reason_codes,
        )

    def test_preview_mode_never_mutates(self):
        outcome, backend, provider = self.process()
        self.assertTrue(outcome.persistence_eligibility.allowed)
        self.assertEqual(outcome.persistence.status, "preview_only")
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(backend.mutations, [])
        self.assertIsNone(backend.state["structured_extraction"])

    def test_direct_save_requires_explicit_boolean_authorization(self):
        backend = MockHasura()
        repo = JobRepository(backend)
        snapshot = repo.fetch_job_for_extraction(self.row["id"])
        for authorization in (False, None, 1, "true"):
            with self.subTest(authorization=authorization):
                outcome = repo.save_structured_extraction(
                    snapshot,
                    self.result,
                    self.fingerprint,
                    CONFIG,
                    authorize_write=authorization,
                )
                self.assertEqual(outcome.status, "not_authorized")
        self.assertFalse(backend.mutations)

    def test_atomic_authorized_save_writes_result_and_hash_in_one_mutation(self):
        outcome, backend, provider = self.process(save=True)
        self.assertEqual(outcome.persistence.status, "saved")
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(len(backend.mutations), 1)
        operation, variables = backend.mutations[0]
        self.assertIn(
            "_set: {structured_extraction: $result, extraction_input_hash: $fingerprint}",
            operation,
        )
        self.assertEqual(variables["fingerprint"], outcome.input_fingerprint)
        self.assertEqual(
            backend.state["structured_extraction"]["result"],
            outcome.result.model_dump(mode="json"),
        )
        self.assertTrue(outcome.current_invocation["mutation_attempted"])
        self.assertGreater(
            outcome.persistence.serialized_envelope_bytes,
            outcome.persistence.serialized_result_bytes,
        )

    def test_cache_hit_save_is_idempotent_no_mutation_or_model_call(self):
        outcome, backend, provider = self.process(
            MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest),
            save=True,
        )
        self.assertEqual(outcome.persistence.status, "already_stored")
        self.assertFalse(outcome.current_invocation["mutation_attempted"])
        self.assertFalse(backend.mutations)
        provider.assert_not_called()

    def test_force_refresh_failed_inference_never_overwrites_good_cache(self):
        backend = MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest)
        before = copy.deepcopy(backend.state)
        outcome = process_job(
            self.row["id"],
            repository=JobRepository(backend),
            ollama_call=Mock(side_effect=TimeoutError),
            configuration=CONFIG,
            force_refresh=True,
            save=True,
        )
        self.assertEqual(outcome.persistence.status, "blocked")
        self.assertFalse(backend.mutations)
        self.assertEqual(backend.state, before)

    def test_forced_all_unknown_can_store_partial_but_default_cache_rejects(self):
        backend = MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest)

        def provider(payload):
            body = json.loads(payload["prompt"].split("\n", 1)[1])
            return {
                "done": True,
                "done_reason": "stop",
                "response": json.dumps(
                    {
                        "tasks": {
                            t["id"]: {"disposition": "not_found"} for t in body["tasks"]
                        }
                    }
                ),
            }

        outcome = process_job(
            self.row["id"],
            repository=JobRepository(backend),
            ollama_call=provider,
            configuration=CONFIG,
            force_refresh=True,
            save=True,
        )
        self.assertEqual(outcome.persistence.status, "saved")
        self.assertTrue(outcome.persistence_eligibility.allowed)
        self.assertFalse(outcome.cache_reuse_eligibility.allowed)
        self.assertTrue(outcome.result.diagnostics.all_unknown_response)
        self.assertEqual(len(backend.mutations), 1)
        self.assertNotEqual(backend.state["structured_extraction"], self.stored)

    def test_concurrent_jd_change_returns_conflict_without_retry(self):
        backend = MockHasura()
        backend.before_update = lambda state: state.update(
            job_description="Changed after fetch"
        )
        outcome, backend, provider = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")
        self.assertIsNone(backend.state["structured_extraction"])
        self.assertEqual(len(backend.mutations), 1)
        self.assertEqual(provider.call_count, 1)

    def test_concurrent_raw_array_order_change_returns_conflict(self):
        backend = MockHasura()
        backend.state["raw_source_data"]["order"] = ["A", "B"]
        backend.before_update = lambda state: state["raw_source_data"].update(
            order=["B", "A"]
        )
        outcome, backend, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")
        self.assertEqual(len(backend.mutations), 1)

    def test_concurrent_raw_integer_float_change_returns_conflict(self):
        backend = MockHasura()
        backend.state["raw_source_data"]["number"] = 1
        backend.before_update = lambda state: state["raw_source_data"].update(
            number=1.0
        )
        outcome, backend, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")

    def test_another_writer_newer_extraction_cannot_be_overwritten(self):
        backend = MockHasura(stored=self.stored, stored_hash=self.fingerprint.digest)

        def other_writer(state):
            state["structured_extraction"]["write_id"] = str(uuid4())

        backend.before_update = other_writer
        outcome, backend, _ = self.process(backend, force_refresh=True, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")
        self.assertEqual(len(backend.mutations), 1)

    def test_changed_prior_hash_alone_returns_conflict(self):
        backend = MockHasura()
        backend.before_update = lambda state: state.update(
            extraction_input_hash="f" * 64
        )
        outcome, _, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")

    def test_snapshot_hash_mismatch_blocks_before_mutation(self):
        backend = MockHasura()
        repo = JobRepository(backend)
        snapshot = repo.fetch_job_for_extraction(self.row["id"])
        bad = replace(self.fingerprint, digest="0" * 64)
        outcome = repo.save_structured_extraction(
            snapshot, self.result, bad, CONFIG, authorize_write=True
        )
        self.assertEqual(outcome.status, "conflict")
        self.assertFalse(outcome.mutation_attempted)
        self.assertFalse(backend.mutations)

    def test_zero_rows_is_explicit_conflict(self):
        backend = MockHasura()
        backend.mutation_response = {
            "update_jobs": {"affected_rows": 0, "returning": []}
        }
        outcome, _, _ = self.process(backend, save=True)
        self.assertEqual(
            outcome.persistence.reason_codes, ("source_or_stored_extraction_changed",)
        )
        self.assertEqual(outcome.current_invocation["graphql_mutations"], 1)

    def test_malformed_or_multiple_row_write_response_is_unconfirmed(self):
        for response in (
            {},
            {"update_jobs": None},
            {"update_jobs": {"affected_rows": 2, "returning": []}},
            {"update_jobs": {"affected_rows": True, "returning": []}},
        ):
            with self.subTest(response=response):
                backend = MockHasura()
                backend.mutation_response = response
                outcome, backend, _ = self.process(backend, save=True)
                self.assertEqual(outcome.persistence.status, "outcome_unknown")
                self.assertEqual(len(backend.mutations), 1)

    def test_lost_mutation_response_is_not_retried_or_claimed_rollback(self):
        backend = MockHasura()

        def transport(operation, variables):
            response = backend(operation, variables)
            if operation == SAVE_EXTRACTION_MUTATION:
                raise TimeoutError("Response lost after a mocked commit")
            return response

        outcome, _, provider = self.process(transport, save=True)
        self.assertEqual(outcome.persistence.status, "outcome_unknown")
        self.assertIsNotNone(backend.state["structured_extraction"])
        self.assertEqual(len(backend.mutations), 1)
        self.assertEqual(provider.call_count, 1)

    def test_canonical_id_never_selected_or_mutated(self):
        backend = MockHasura()
        canonical = backend.state["canonical_job_id"]
        outcome, backend, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "saved")
        self.assertEqual(backend.state["canonical_job_id"], canonical)
        for operation, variables in backend.calls:
            self.assertNotIn("canonical_job_id", operation)
            self.assertNotIn("canonical_job_id", canonical_json(variables))

    def test_posted_date_and_exact_original_evidence_survive_storage(self):
        backend = MockHasura()
        backend.state["posted_at"] = "2026-11-16T00:05:10Z"
        outcome, backend, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "saved")
        self.assertEqual(outcome.result.fields.posted_date.isoformat(), "2026-11-16")
        evidence = next(
            e for e in outcome.result.evidence if e.field_name == "posted_date"
        )
        self.assertEqual(evidence.original_value, "2026-11-16T00:05:10Z")
        self.assertEqual(
            backend.state["structured_extraction"]["result"]["fields"]["posted_date"],
            "2026-11-16",
        )

    def test_json_guard_preserves_keys_array_order_strings_and_number_types(self):
        value = {"long_key": [1, 1.0, True, None, "x\\y\nZ"], "z": {"n": 1.25e-6}}
        pattern = jsonb_snapshot_pattern(value)
        pg_text = (
            '{"z": {"n": 0.00000125}, "long_key": [1, 1.00, true, null, "x\\\\y\\nZ"]}'
        )
        self.assertIsNotNone(re.fullmatch(pattern, pg_text))
        for changed in (
            '{"z":{"n":0.00000125},"long_key":[1.0,1.0,true,null,"x\\\\y\\nZ"]}',
            '{"z":{"n":0.00000125},"long_key":[1,true,1.0,null,"x\\\\y\\nZ"]}',
        ):
            self.assertIsNone(re.fullmatch(pattern, changed))

    def test_json_guard_empty_values_and_no_unsupplied_keys(self):
        for value in ({}, [], {"a": None}, {"a": []}, "Unicode Ω", False):
            self.assertIsNotNone(
                re.fullmatch(
                    jsonb_snapshot_pattern(value), json.dumps(value, ensure_ascii=False)
                )
            )
        self.assertIsNone(
            re.fullmatch(jsonb_snapshot_pattern({"a": 1, "b": 2}), '{"a":1,"c":2}')
        )

    def test_guard_limit_fails_closed(self):
        with self.assertRaisesRegex(RepositoryError, "json_guard_object_unsupported"):
            jsonb_snapshot_pattern({str(i): i for i in range(256)})
        backend = MockHasura(stored="x" * (512 * 1024))
        outcome, backend, _ = self.process(backend, save=True)
        self.assertEqual(outcome.persistence.status, "blocked")
        self.assertIn("json_guard_too_large", outcome.persistence.reason_codes)
        self.assertFalse(backend.mutations)

    def test_guard_uses_null_predicates_and_excludes_unverified_revision_fields(self):
        snapshot = JobRepository(MockHasura()).fetch_job_for_extraction(self.row["id"])
        guard = persistence_guard(snapshot)
        self.assertIn({"structured_extraction": {"_is_null": True}}, guard["_and"])
        self.assertNotIn("updated_at", canonical_json(guard))
        self.assertNotIn("first_seen_at", canonical_json(guard))
        self.assertNotIn("last_seen_at", canonical_json(guard))
        self.assertIn("_cast", canonical_json(guard))

    def test_non_boolean_save_cannot_authorize_a_write(self):
        with self.assertRaises(TypeError):
            self.process(save="yes")

    def test_cli_default_preview_has_no_mutation(self):
        backend = MockHasura()
        provider = Mock(side_effect=replay_provider)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = cli(
                ["--job-id", self.row["id"], "--model-digest", DIGEST],
                graphql_call=backend,
                ollama_call=provider,
                model_name=CONFIG.model.name,
            )
        self.assertEqual(status, 0)
        self.assertEqual(
            json.loads(out.getvalue())["persistence"]["status"], "preview_only"
        )
        self.assertFalse(backend.mutations)

    def test_cli_save_requires_flag_and_uses_only_injected_transports(self):
        backend = MockHasura()
        provider = Mock(side_effect=replay_provider)
        with contextlib.redirect_stdout(io.StringIO()):
            status = cli(
                ["--job-id", self.row["id"], "--save", "--model-digest", DIGEST],
                graphql_call=backend,
                ollama_call=provider,
                model_name=CONFIG.model.name,
            )
        self.assertEqual(status, 0)
        self.assertEqual(len(backend.mutations), 1)

    def test_cli_save_tag_only_configuration_is_blocked(self):
        backend = MockHasura()
        provider = Mock(side_effect=replay_provider)
        with (
            patch.dict("os.environ", {}, clear=True),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            status = cli(
                ["--job-id", self.row["id"], "--save"],
                graphql_call=backend,
                ollama_call=provider,
                model_name=CONFIG.model.name,
            )
        self.assertEqual(status, 3)
        self.assertFalse(backend.mutations)

    def test_cli_help_does_not_import_application_or_read_credentials(self):
        with (
            patch.dict("sys.modules", {"main": None}),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as exit_status,
        ):
            cli(["--help"])
        self.assertEqual(exit_status.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
