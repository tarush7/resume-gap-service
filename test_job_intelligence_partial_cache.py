"""Phase C.1 policy regressions: saved fixtures and injected mocks only."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from job_intelligence.cache import (
    CACHE_POLICY_VERSION,
    FINGERPRINT_VERSION,
    PERSISTENCE_POLICY_VERSION,
    PERSISTENCE_VERSION,
    ExtractionConfiguration,
    ModelIdentity,
    build_fingerprint,
    cache_reuse_eligibility,
    canonical_json,
    current_versions,
    lookup_cached_extraction,
    make_stored_extraction,
    persistence_eligibility,
    preview_persistence_eligibility,
)
from job_intelligence.extraction import extract_job
from job_intelligence.processing import process_job
from job_intelligence.repository import JobRepository, persistence_guard
from job_intelligence_preview import main as cli
from test_job_intelligence_persistence import CONFIG, SAVED, MockHasura, load_case

PARTIAL_CASES = (
    "02_indeed_semantic_traps",
    "05_information_poor",
    "real_linkedin",
    "real_naukri",
)


def replay_case(case):
    return json.loads((SAVED / case / "raw-ollama-response.json").read_text())


def unknown_provider(payload):
    request = json.loads(payload["prompt"].split("\n", 1)[1])
    return {
        "model": CONFIG.model.name,
        "done": True,
        "done_reason": "stop",
        "response": json.dumps(
            {"tasks": {t["id"]: {"disposition": "not_found"} for t in request["tasks"]}}
        ),
    }


class PartialCacheTest(unittest.TestCase):
    def setUp(self):
        self.row, self.result = load_case("real_naukri")
        self.fingerprint = build_fingerprint(self.row, CONFIG)
        self.stored = make_stored_extraction(
            self.result, self.row, CONFIG, self.fingerprint
        )

    def backend(self):
        return MockHasura(
            row=self.row, stored=self.stored, stored_hash=self.fingerprint.digest
        )

    def lookup(self, allow=False, **changes):
        options = {
            "row": self.row,
            "stored": self.stored,
            "stored_hash": self.fingerprint.digest,
            "configuration": CONFIG,
            "allow_partial_cache": allow,
        }
        options.update(changes)
        return lookup_cached_extraction(**options)

    def process(self, *, backend=None, provider=None, **options):
        if backend is None:
            backend = self.backend()
        if provider is None:
            provider = Mock(return_value=replay_case("real_naukri"))
        outcome = process_job(
            self.row["id"],
            repository=JobRepository(backend),
            ollama_call=provider,
            configuration=CONFIG,
            **options,
        )
        return outcome, backend, provider

    def test_completed_partial_preview_is_eligible_with_trusted_fixture_identity(self):
        decision = preview_persistence_eligibility(self.result, self.row, CONFIG)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.policy_version, PERSISTENCE_POLICY_VERSION)
        self.assertEqual(self.result.metrics.accepted_llm_field_count, 0)
        self.assertIs(persistence_eligibility, preview_persistence_eligibility)

    def test_unknown_and_empty_content_diagnostics_survive_storage_exactly(self):
        for case in PARTIAL_CASES:
            row, result = load_case(case)
            before = result.model_dump(mode="json")
            stored = make_stored_extraction(
                result, row, CONFIG, build_fingerprint(row, CONFIG)
            )
            with self.subTest(case=case):
                self.assertEqual(stored["result"], before)
                self.assertTrue(stored["result"]["diagnostics"]["empty_useful_content"])
                self.assertEqual(result.model_dump(mode="json"), before)
                for field in result.unresolved_fields:
                    self.assertIsNone(stored["result"]["fields"][field])

    def test_only_company_title_and_date_is_insufficient(self):
        row = copy.deepcopy(self.row)
        row.update(
            company="ExampleCo",
            job_title="Engineer",
            location=None,
            employment_type=None,
            seniority_level=None,
            raw_source_data={},
            job_description="Further details about this opportunity are not provided.",
        )
        result = extract_job(
            row, ollama_call=unknown_provider, model_name=CONFIG.model.name
        )
        self.assertEqual(
            {k for k, v in result.fields.model_dump().items() if v is not None},
            {"company", "title", "posted_date"},
        )
        self.assertIn(
            "insufficient_deterministic_information",
            preview_persistence_eligibility(result, row, CONFIG).reason_codes,
        )
        with self.assertRaises(ValueError):
            make_stored_extraction(result, row, CONFIG, build_fingerprint(row, CONFIG))

    def test_default_cache_keeps_conservative_content_gates(self):
        for case in PARTIAL_CASES:
            row, result = load_case(case)
            decision = cache_reuse_eligibility(result, row, CONFIG)
            with self.subTest(case=case):
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.policy_version, CACHE_POLICY_VERSION)
                self.assertIn("empty_useful_content", decision.reason_codes)
                self.assertIn("no_new_useful_fields", decision.reason_codes)

    def test_optional_partial_cache_accepts_all_four_valid_partial_cases(self):
        for case in PARTIAL_CASES:
            row, result = load_case(case)
            fingerprint = build_fingerprint(row, CONFIG)
            stored = make_stored_extraction(result, row, CONFIG, fingerprint)
            with self.subTest(case=case):
                self.assertFalse(
                    lookup_cached_extraction(
                        row, stored, fingerprint.digest, CONFIG
                    ).hit
                )
                lookup = lookup_cached_extraction(
                    row, stored, fingerprint.digest, CONFIG, allow_partial_cache=True
                )
                self.assertTrue(lookup.hit)
                self.assertEqual(
                    lookup.result.model_dump(mode="json"), stored["result"]
                )

    def test_partial_hit_makes_zero_generations_preserving_historical_metrics(self):
        before = copy.deepcopy(self.stored)
        outcome, backend, provider = self.process(allow_partial_cache=True)
        provider.assert_not_called()
        self.assertTrue(outcome.cache_hit)
        self.assertEqual(outcome.current_invocation["model_calls"], 0)
        self.assertEqual(outcome.result.metrics.model_calls, 1)
        self.assertEqual(outcome.result.model_dump(mode="json"), before["result"])
        self.assertEqual(self.stored, before)
        self.assertFalse(backend.mutations)
        self.assertEqual(outcome.preview_kind, "completed_partial_preview")
        data = outcome.to_dict()
        self.assertTrue(data["cache"]["allow_partial_cache"])
        self.assertTrue(data["cache_reuse_eligibility"]["allowed"])

    def test_default_cache_miss_generates_one_preview_without_saving(self):
        outcome, backend, provider = self.process()
        self.assertFalse(outcome.cache_hit)
        self.assertEqual(provider.call_count, 1)
        self.assertTrue(outcome.persistence_eligibility.allowed)
        self.assertFalse(outcome.cache_reuse_eligibility.allowed)
        self.assertEqual(outcome.persistence.status, "preview_only")
        self.assertFalse(backend.mutations)

    def test_incomplete_processing_is_not_labeled_a_completed_partial_preview(self):
        provider = Mock(side_effect=TimeoutError("offline failure"))
        outcome, backend, _ = self.process(force_refresh=True, provider=provider)
        self.assertEqual(outcome.preview_kind, "unqualified_preview")
        self.assertFalse(outcome.persistence_eligibility.allowed)
        self.assertFalse(backend.mutations)

    def test_force_refresh_bypasses_both_cache_modes(self):
        for allow in (False, True):
            outcome, backend, provider = self.process(
                force_refresh=True, allow_partial_cache=allow
            )
            with self.subTest(allow_partial_cache=allow):
                self.assertFalse(outcome.cache_hit)
                self.assertEqual(outcome.cache_miss_reasons, ("forced_refresh",))
                self.assertEqual(provider.call_count, 1)
                self.assertFalse(backend.mutations)

    def test_changed_source_invalidates_both_cache_modes(self):
        for field, value in (
            ("job_description", self.row["job_description"] + " "),
            ("employment_type", "changed source"),
            ("raw_source_data", {**self.row["raw_source_data"], "new": True}),
        ):
            row = copy.deepcopy(self.row)
            row[field] = value
            for allow in (False, True):
                with self.subTest(field=field, allow=allow):
                    lookup = self.lookup(allow, row=row)
                    self.assertFalse(lookup.hit)
                    self.assertEqual(
                        lookup.reason_codes, ("input_fingerprint_mismatch",)
                    )

    def test_changed_extraction_versions_invalidate_both_modes(self):
        for version in current_versions():
            config = replace(
                CONFIG, versions={**current_versions(), version: "changed"}
            )
            for allow in (False, True):
                with self.subTest(version=version, allow=allow):
                    self.assertFalse(self.lookup(allow, configuration=config).hit)

    def test_changed_model_digest_invalidates_both_modes(self):
        config = replace(
            CONFIG, model=ModelIdentity(name=CONFIG.model.name, digest="b" * 64)
        )
        for allow in (False, True):
            self.assertFalse(self.lookup(allow, configuration=config).hit)

    def test_untrusted_identity_blocks_storage_and_both_cache_modes(self):
        config = ExtractionConfiguration(ModelIdentity(name=CONFIG.model.name))
        self.assertIn(
            "immutable_model_identity_missing",
            preview_persistence_eligibility(self.result, self.row, config).reason_codes,
        )
        for allow in (False, True):
            self.assertFalse(self.lookup(allow, configuration=config).hit)
            self.assertIn(
                "immutable_model_identity_missing",
                cache_reuse_eligibility(
                    self.result, self.row, config, allow_partial_cache=allow
                ).reason_codes,
            )

    def test_partial_mode_revalidates_result_versions_even_with_matching_envelope(self):
        for version in current_versions():
            stored = copy.deepcopy(self.stored)
            stored["result"]["metadata"][version] = "old"
            for allow in (False, True):
                with self.subTest(version=version, allow=allow):
                    self.assertFalse(self.lookup(allow, stored=stored).hit)

    def test_review_and_inspection_cannot_be_waived_by_partial_mode(self):
        for case in ("03_naukri_contradiction", "real_indeed"):
            row, result = load_case(case)
            fingerprint = build_fingerprint(row, CONFIG)
            stored = copy.deepcopy(self.stored)
            stored.update(
                input_fingerprint=fingerprint.digest,
                result=result.model_dump(mode="json"),
            )
            self.assertFalse(
                preview_persistence_eligibility(result, row, CONFIG).allowed
            )
            for allow in (False, True):
                with self.subTest(case=case, allow=allow):
                    self.assertFalse(
                        lookup_cached_extraction(
                            row,
                            stored,
                            fingerprint.digest,
                            CONFIG,
                            allow_partial_cache=allow,
                        ).hit
                    )

    def test_failed_incomplete_and_malformed_processing_block_every_policy(self):
        for mutation in (
            "inference",
            "provider",
            "schema",
            "tasks",
            "context",
            "full_source",
            "contract",
        ):
            data = self.result.model_dump(mode="json")
            if mutation == "inference":
                data.update(inference_status="failed", extraction_status="incomplete")
            elif mutation == "provider":
                data["metrics"]["provider"]["done"] = False
            elif mutation == "schema":
                data["diagnostics"]["response_schema_status"] = "invalid"
            elif mutation == "tasks":
                data["diagnostics"]["task_accounting"]["received"].pop()
            elif mutation == "context":
                data["diagnostics"]["skip_reason"] = "context_budget_exceeded"
            elif mutation == "full_source":
                data["metadata"]["full_source_processed"] = False
            else:
                data.pop("fields")
            stored = {**copy.deepcopy(self.stored), "result": data}
            with self.subTest(mutation=mutation):
                self.assertFalse(
                    preview_persistence_eligibility(data, self.row, CONFIG).allowed
                )
                for allow in (False, True):
                    self.assertFalse(self.lookup(allow, stored=stored).hit)

    def test_provenance_is_revalidated_after_matching_envelope_and_hash(self):
        stored = copy.deepcopy(self.stored)
        stored["result"]["source_metadata"]["forged"] = True
        for allow in (False, True):
            lookup = self.lookup(allow, stored=stored)
            self.assertFalse(lookup.hit)
            self.assertIn("evidence_input_mismatch", lookup.reason_codes)

    def test_protected_deterministic_values_still_cannot_change(self):
        stored = copy.deepcopy(self.stored)
        result = stored["result"]
        result["fields"]["company"] = "Different Employer"
        for evidence in result["evidence"]:
            if evidence["field_name"] == "company":
                evidence.update(
                    normalized_value="Different Employer",
                    extraction_method="deterministic",
                    normalization_rule="forged_rule",
                )
        self.assertIn(
            "protected_deterministic_value_changed",
            preview_persistence_eligibility(result, self.row, CONFIG).reason_codes,
        )
        for allow in (False, True):
            self.assertFalse(self.lookup(allow, stored=stored).hit)

    def test_accepted_field_metrics_cannot_be_forged_to_zero(self):
        row, result = load_case()
        data = result.model_dump(mode="json")
        data["metrics"]["accepted_llm_field_count"] = 0
        for decision in (
            preview_persistence_eligibility(data, row, CONFIG),
            cache_reuse_eligibility(data, row, CONFIG, allow_partial_cache=True),
        ):
            self.assertIn("accepted_field_metrics_mismatch", decision.reason_codes)

    def test_partial_mode_cannot_accept_fields_from_tasks_reported_unknown(self):
        row, result = load_case()
        data = result.model_dump(mode="json")
        accounting = data["diagnostics"]["task_accounting"]
        accounting["dispositions"] = {
            name: "not_found" for name in accounting["requested"]
        }
        data["diagnostics"]["all_unknown_response"] = False
        for decision in (
            preview_persistence_eligibility(data, row, CONFIG),
            cache_reuse_eligibility(data, row, CONFIG, allow_partial_cache=True),
        ):
            self.assertIn(
                "accepted_field_task_disposition_mismatch", decision.reason_codes
            )

    def test_old_envelope_is_invalidated_without_automatic_rewrite(self):
        path = (
            Path(__file__).parent
            / "verification/job-intelligence-phase-c/graphql/save_variables.example.json"
        )
        old = json.loads(path.read_text())
        row, _ = load_case()
        before = copy.deepcopy(old)
        for allow in (False, True):
            self.assertFalse(
                lookup_cached_extraction(
                    row,
                    old["result"],
                    old["fingerprint"],
                    CONFIG,
                    allow_partial_cache=allow,
                ).hit
            )
            # Matching the outer column hash cannot skip envelope/config validation.
            self.assertFalse(
                lookup_cached_extraction(
                    row,
                    old["result"],
                    build_fingerprint(row, CONFIG).digest,
                    CONFIG,
                    allow_partial_cache=allow,
                ).hit
            )
        self.assertEqual(old, before)

    def test_policy_versions_are_explicit_without_changing_envelope_shape(self):
        self.assertEqual(
            self.stored["configuration"]["policy_version"], PERSISTENCE_POLICY_VERSION
        )
        self.assertEqual(self.stored["storage_version"], PERSISTENCE_VERSION)
        self.assertEqual(self.stored["fingerprint_version"], FINGERPRINT_VERSION)
        self.assertNotIn("allow_partial_cache", canonical_json(self.stored))
        self.assertNotIn("cache_policy_version", self.stored["configuration"])

    def test_cache_preference_does_not_change_identity_or_extraction_requests(self):
        payloads = []
        outcomes = []
        for allow in (False, True):
            provider = Mock(
                side_effect=lambda payload: (
                    payloads.append(copy.deepcopy(payload)),
                    replay_case("real_naukri"),
                )[1]
            )
            outcome, _, _ = self.process(
                force_refresh=True, allow_partial_cache=allow, provider=provider
            )
            outcomes.append(outcome)
        self.assertEqual(outcomes[0].input_fingerprint, outcomes[1].input_fingerprint)
        self.assertEqual(payloads[0], payloads[1])
        self.assertEqual(outcomes[0].result.fields, outcomes[1].result.fields)
        self.assertEqual(outcomes[0].result.evidence, outcomes[1].result.evidence)
        self.assertEqual(outcomes[0].result.diagnostics, outcomes[1].result.diagnostics)

    def test_enriched_cache_hits_in_both_modes_and_is_labeled(self):
        row, result = load_case()
        fp = build_fingerprint(row, CONFIG)
        stored = make_stored_extraction(result, row, CONFIG, fp)
        for allow in (False, True):
            provider = Mock(side_effect=AssertionError("No generation expected"))
            outcome = process_job(
                row["id"],
                repository=JobRepository(MockHasura(row, stored, fp.digest)),
                ollama_call=provider,
                configuration=CONFIG,
                allow_partial_cache=allow,
            )
            self.assertTrue(outcome.cache_hit)
            self.assertEqual(outcome.preview_kind, "enriched_preview")
            provider.assert_not_called()

    def test_partial_cache_option_alone_never_authorizes_saving(self):
        outcome, backend, provider = self.process(
            backend=MockHasura(row=self.row), allow_partial_cache=True
        )
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(outcome.persistence.status, "preview_only")
        self.assertFalse(backend.mutations)

    def test_partial_save_is_atomic_and_does_not_promote_canonical_jobs(self):
        backend = MockHasura(row=self.row)
        canonical = backend.state["canonical_job_id"]
        outcome, backend, _ = self.process(backend=backend, save=True)
        self.assertEqual(outcome.persistence.status, "saved")
        self.assertEqual(len(backend.mutations), 1)
        variables = backend.mutations[0][1]
        self.assertEqual(
            backend.state["extraction_input_hash"], outcome.input_fingerprint
        )
        self.assertEqual(backend.state["structured_extraction"], variables["result"])
        self.assertEqual(backend.state["canonical_job_id"], canonical)
        self.assertNotIn("canonical_job_id", canonical_json(variables))

    def test_direct_partial_save_still_requires_explicit_authorization(self):
        backend = MockHasura(row=self.row)
        repo = JobRepository(backend)
        snapshot = repo.fetch_job_for_extraction(self.row["id"])
        outcome = repo.save_structured_extraction(
            snapshot, self.result, self.fingerprint, CONFIG
        )
        self.assertEqual(outcome.status, "not_authorized")
        self.assertFalse(backend.mutations)

    def test_partial_hit_with_save_is_idempotent(self):
        outcome, backend, provider = self.process(allow_partial_cache=True, save=True)
        self.assertEqual(outcome.persistence.status, "already_stored")
        self.assertFalse(backend.mutations)
        provider.assert_not_called()

    def test_partial_save_preserves_full_snapshot_guard(self):
        backend = MockHasura(row=self.row)
        repo = JobRepository(backend)
        snapshot = repo.fetch_job_for_extraction(self.row["id"])
        expected = persistence_guard(snapshot)
        outcome = repo.save_structured_extraction(
            snapshot, self.result, self.fingerprint, CONFIG, authorize_write=True
        )
        self.assertEqual(outcome.status, "saved")
        self.assertEqual(backend.mutations[0][1]["guard"], expected)

    def test_concurrent_source_change_blocks_partial_save(self):
        backend = MockHasura(row=self.row)
        backend.before_update = lambda state: state.update(
            job_description=state["job_description"] + " changed"
        )
        outcome, backend, _ = self.process(backend=backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")
        self.assertIsNone(backend.state["structured_extraction"])
        self.assertEqual(len(backend.mutations), 1)

    def test_concurrent_preview_change_blocks_partial_save(self):
        backend = self.backend()
        backend.before_update = lambda state: state["structured_extraction"].update(
            write_id="00000000-0000-4000-8000-000000000001"
        )
        outcome, backend, _ = self.process(backend=backend, save=True)
        self.assertEqual(outcome.persistence.status, "conflict")
        self.assertEqual(len(backend.mutations), 1)

    def test_partial_save_with_lost_response_remains_indeterminate_without_retry(self):
        backend = MockHasura(row=self.row)

        def transport(query, variables):
            data = backend(query, variables)
            if query.lstrip().startswith("mutation"):
                raise TimeoutError("mock response lost after commit")
            return data

        provider = Mock(return_value=replay_case("real_naukri"))
        outcome = process_job(
            self.row["id"],
            repository=JobRepository(transport),
            ollama_call=provider,
            configuration=CONFIG,
            save=True,
        )
        self.assertEqual(outcome.persistence.status, "outcome_unknown")
        self.assertEqual(len(backend.mutations), 1)
        self.assertIsNotNone(backend.state["structured_extraction"])

    def test_cache_result_is_a_deep_copy_in_partial_mode(self):
        lookup = self.lookup(True)
        lookup.result.fields.skills.append("mutated client copy")
        again = self.lookup(True)
        self.assertNotIn("mutated client copy", again.result.fields.skills)

    def test_cli_opt_in_uses_partial_cache_without_generation_or_write(self):
        backend = self.backend()
        provider = Mock(side_effect=AssertionError("No generation expected"))
        with (
            patch.dict(os.environ, {}, clear=True),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            code = cli(
                [
                    "--job-id",
                    self.row["id"],
                    "--model-digest",
                    CONFIG.model.digest,
                    "--allow-partial-cache",
                ],
                graphql_call=backend,
                ollama_call=provider,
                model_name=CONFIG.model.name,
            )
        self.assertEqual(code, 0)
        data = json.loads(output.getvalue())
        self.assertTrue(data["cache"]["hit"])
        self.assertEqual(data["current_invocation"]["model_calls"], 0)
        self.assertEqual(data["result"]["metrics"], self.stored["result"]["metrics"])
        provider.assert_not_called()
        self.assertFalse(backend.mutations)

    def test_cli_defaults_to_conservative_cache(self):
        backend = self.backend()
        provider = Mock(return_value=replay_case("real_naukri"))
        with (
            patch.dict(os.environ, {}, clear=True),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            code = cli(
                ["--job-id", self.row["id"], "--model-digest", CONFIG.model.digest],
                graphql_call=backend,
                ollama_call=provider,
                model_name=CONFIG.model.name,
            )
        self.assertEqual(code, 0)
        data = json.loads(output.getvalue())
        self.assertFalse(data["cache"]["hit"])
        self.assertFalse(data["cache"]["allow_partial_cache"])
        self.assertEqual(provider.call_count, 1)
        self.assertFalse(backend.mutations)

    def test_non_boolean_partial_cache_preferences_are_rejected(self):
        for flag in (1, "true", None):
            with self.subTest(flag=flag):
                with self.assertRaises(TypeError):
                    self.lookup(flag)
                with self.assertRaises(TypeError):
                    self.process(allow_partial_cache=flag)
                with self.assertRaises(TypeError):
                    cache_reuse_eligibility(
                        self.result, self.row, CONFIG, allow_partial_cache=flag
                    )


if __name__ == "__main__":
    unittest.main()
