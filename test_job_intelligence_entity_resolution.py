"""Checkpoint 03: synthetic relationship fixtures and mocked read-only transport."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import tempfile
import unittest
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from job_intelligence.entity_resolution import (
    MATCHING_POLICY_VERSION,
    compare_listings,
    normalize_listing,
    resolve_jobs,
)
from job_intelligence.matching import (
    normalize_application_url,
    normalize_company,
    normalize_description,
    normalize_title,
)
from job_intelligence_dedupe_preview import (
    COUNT_QUERY,
    MATCHING_FIELDS,
    SCHEMA_QUERY,
    SOURCE_QUERY,
    canonical_schema_mapping,
    fetch_dataset,
)
from job_intelligence_dedupe_preview import (
    main as cli,
)

URL = "https://careers.example.test/jobs/REQ-100"
DESCRIPTION = "Build reliable data platforms and maintain production systems. Collaborate with engineers and product teams on scalable services, documentation, testing and data quality."


def listing(
    number, source="linkedin", *, url=URL, req=None, namespace="example-hr", **changes
):
    row = {
        "id": str(UUID(int=number)),
        "source": source,
        "external_job_id": f"provider-{number}",
        "job_url": f"https://{source}.example.test/listing/{number}",
        "canonical_job_url": f"https://{source}.example.test/listing/{number}",
        "company": "Example Labs",
        "job_title": "Senior Data Engineer",
        "location": "Bengaluru, Karnataka, India",
        "job_description": DESCRIPTION,
        "employment_type": "Full Time",
        "seniority_level": None,
        "posted_at": "2026-11-01T00:00:00Z",
        "raw_source_data": {},
        "is_active": True,
        "first_seen_at": None,
        "last_seen_at": None,
        "canonical_job_id": None,
        "updated_at": "2026-11-01T00:00:00Z",
    }
    if url is not None:
        row["raw_source_data"]["normalized_metadata"] = {"apply_url": url}
    if req is not None:
        row["raw_source_data"].update(
            requisition_id=req, requisition_namespace=namespace
        )
    row.update(changes)
    return row


def pair(left, right):
    return compare_listings(normalize_listing(left), normalize_listing(right))


class FakeGraphQL:
    def __init__(self, rows, counts=None):
        self.rows = sorted(copy.deepcopy(rows), key=lambda row: row["id"])
        self.counts = counts or {
            source: sum(row["source"] == source for row in rows)
            for source in {row["source"] for row in rows}
        }
        self.calls = []

    def __call__(self, query, variables):
        assert query.startswith("query "), "Read-only queries required"
        self.calls.append((query, copy.deepcopy(variables)))
        if query == COUNT_QUERY:
            return {
                "total": {"aggregate": {"count": sum(self.counts.values())}},
                **{
                    source: {"aggregate": {"count": self.counts.get(source, 0)}}
                    for source in ("linkedin", "indeed", "naukri")
                },
                "sources": [{"source": source} for source in sorted(self.counts)],
            }
        if query == SOURCE_QUERY:
            return {"jobs": copy.deepcopy(self.rows[: variables["limit"]])}
        if query == SCHEMA_QUERY:
            return {
                "canonical": {"name": "canonical_jobs", "fields": []},
                "jobs": {"name": "jobs", "fields": []},
            }
        if query.startswith("query DedupeAdditionalSourceCounts"):
            return {
                "c" + key[1:]: {"aggregate": {"count": self.counts[value]}}
                for key, value in variables.items()
            }
        raise AssertionError("Unexpected query")


class EntityResolutionTest(unittest.TestCase):
    def test_same_vacancy_specific_url_across_sources(self):
        decision = pair(listing(1), listing(2, "indeed"))
        self.assertEqual(decision.decision, "match")
        self.assertIn(
            "shared_vacancy_application_url", decision.strong_identity_signals
        )

    def test_tracking_parameters_removed_without_changing_identity(self):
        left = listing(1, url=URL + "?utm_source=linkedin&gclid=tracking")
        right = listing(2, "indeed", url=URL + "?utm_campaign=summer")
        self.assertEqual(pair(left, right).decision, "match")

    def test_vacancy_identifying_query_parameters_are_preserved(self):
        a = normalize_application_url(
            "https://careers.example.test/apply?jobId=REQ-100&utm_source=x"
        )
        b = normalize_application_url(
            "https://careers.example.test/apply?jobId=REQ-200&utm_source=x"
        )
        self.assertTrue(a.vacancy_specific)
        self.assertIn("jobId=REQ-100", a.normalized)
        self.assertNotEqual(a.normalized, b.normalized)

    def test_unknown_query_parameters_are_not_silently_removed(self):
        url = normalize_application_url(URL + "?ref=ABC123&source=one&foo=bar")
        self.assertEqual(url.normalized, URL + "?ref=ABC123&source=one&foo=bar")

    def test_meaningful_percent_encoded_paths_are_preserved(self):
        url = normalize_application_url(
            "https://CAREERS.example.test/jobs/REQ%2F100?jobId=REQ-100"
        )
        self.assertIn("REQ%2F100", url.normalized)

    def test_fragment_is_preserved_but_not_unconditionally_trusted(self):
        url = normalize_application_url("https://careers.example.test/#/jobs/REQ-100")
        self.assertIn("#/jobs/REQ-100", url.normalized)
        self.assertFalse(url.vacancy_specific)

    def test_generic_application_urls_do_not_create_strong_identity(self):
        for url in (
            "https://careers.example.test",
            "https://careers.example.test/careers",
            "https://careers.example.test/jobs",
            "https://careers.example.test/apply",
            "https://careers.example.test/application?id=100",
            "https://careers.example.test/search?jobId=REQ-100",
            "https://careers.example.test/login?jobId=REQ-100",
        ):
            with self.subTest(url=url):
                self.assertFalse(normalize_application_url(url).vacancy_specific)
                self.assertNotEqual(
                    pair(listing(1, url=url), listing(2, "indeed", url=url)).decision,
                    "match",
                )

    def test_provider_and_redirect_urls_are_not_direct_employer_identity(self):
        for url in (
            "https://www.linkedin.com/jobs/REQ-100",
            "https://indeed.com/jobs/REQ-100",
            "https://bit.ly/jobs/REQ-100",
            URL + "?redirect=https%3A%2F%2Fother.test",
        ):
            self.assertFalse(normalize_application_url(url).vacancy_specific)

    def test_invalid_url_and_embedded_credentials_are_rejected(self):
        for url in (
            "javascript:alert(1)",
            "https://user:secret@careers.example.test/jobs/REQ100",
            "https://careers.example.test:bad/jobs/REQ100",
            "https://careers.example.test/jobs/REQ 100",
        ):
            self.assertFalse(normalize_application_url(url).vacancy_specific)

    def test_ambiguous_duplicate_query_ids_are_not_trusted(self):
        self.assertFalse(
            normalize_application_url(
                "https://careers.example.test/apply?jobId=REQ-100&jobId=REQ-200"
            ).vacancy_specific
        )

    def test_same_employer_scoped_requisition_id_can_match_without_urls(self):
        decision = pair(
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", url=None, req="REQ-100"),
        )
        self.assertEqual(decision.decision, "match")
        self.assertIn(
            "shared_employer_scoped_requisition", decision.strong_identity_signals
        )

    def test_same_requisition_from_unrelated_employers_does_not_match(self):
        decision = pair(
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", url=None, req="REQ-100", company="Other Labs"),
        )
        self.assertEqual(decision.decision, "no_match")
        self.assertNotIn(
            "shared_employer_scoped_requisition", decision.strong_identity_signals
        )

    def test_missing_requisition_namespace_requires_review(self):
        decision = pair(
            listing(1, url=None, req="REQ-100", namespace=None),
            listing(2, "indeed", url=None, req="REQ-100", namespace=None),
        )
        self.assertEqual(decision.decision, "review")
        self.assertFalse(decision.strong_identity_signals)

    def test_requisition_namespaces_cannot_be_mixed(self):
        decision = pair(
            listing(1, url=None, req="REQ-100", namespace="hr-a"),
            listing(2, "indeed", url=None, req="REQ-100", namespace="hr-b"),
        )
        self.assertEqual(decision.decision, "review")

    def test_distinct_requisition_ids_in_common_scope_are_distinct_vacancies(self):
        decision = pair(
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", url=None, req="REQ-200"),
        )
        self.assertEqual(decision.decision, "no_match")
        self.assertIn(
            "distinct_requisition_ids_in_common_employer_namespace",
            decision.contradictory_evidence,
        )

    def test_shared_url_cannot_override_conflicting_requisitions(self):
        decision = pair(listing(1, req="REQ-100"), listing(2, "indeed", req="REQ-200"))
        self.assertEqual(decision.decision, "review")

    def test_requisition_ids_can_be_read_from_explicit_vacancy_query(self):
        a = normalize_listing(
            listing(1, url="https://careers.example.test/apply?requisitionId=REQ-100")
        )
        self.assertTrue(
            any(
                i.kind == "requisition_id"
                and i.namespace == "url-origin:https://careers.example.test"
                for i in a.identities
            )
        )

    def test_requisition_id_does_not_come_from_generic_raw_id_or_reference(self):
        row = listing(1, url=None)
        row["raw_source_data"].update(
            id="REQ-100", referenceCode="REQ-100", companyId="REQ-100"
        )
        self.assertFalse(
            any(i.kind == "requisition_id" for i in normalize_listing(row).identities)
        )

    def test_matching_external_ids_across_providers_are_not_vacancy_identity(self):
        decision = pair(
            listing(1, url=None, external_job_id="same-id"),
            listing(2, "indeed", url=None, external_job_id="same-id"),
        )
        self.assertEqual(decision.decision, "review")
        self.assertFalse(decision.strong_identity_signals)
        self.assertIn("provider_ids_are_source_scoped", decision.missing_evidence)

    def test_company_case_whitespace_and_supported_punctuation(self):
        self.assertEqual(
            normalize_company(" ACME, Inc. "), normalize_company("acme inc")
        )
        self.assertEqual(
            pair(
                listing(1, company="ACME, Inc."),
                listing(2, "indeed", company="acme inc"),
            ).decision,
            "match",
        )

    def test_subsidiaries_staffing_clients_and_legal_suffixes_not_equated(self):
        for company in (
            "Example Labs Staffing",
            "Example Labs Subsidiary",
            "Example Labs Ltd",
            "Example Lab",
            "Example Group",
        ):
            decision = pair(listing(1), listing(2, "indeed", company=company))
            self.assertEqual(decision.decision, "review")
            self.assertIn("incompatible_company", decision.contradictory_evidence)

    def test_role_seniority_and_title_punctuation_are_preserved(self):
        self.assertEqual(
            normalize_title("Senior Data-Engineer"),
            normalize_title("Senior Data Engineer"),
        )
        self.assertNotEqual(
            normalize_title("C++ Developer"), normalize_title("C# Developer")
        )
        self.assertEqual(
            pair(
                listing(1), listing(2, "indeed", job_title="Principal Data Engineer")
            ).decision,
            "review",
        )

    def test_same_company_title_location_and_description_without_identity_is_review(
        self,
    ):
        decision = pair(listing(1, url=None), listing(2, "indeed", url=None))
        self.assertEqual(decision.decision, "review")
        self.assertEqual(decision.description_similarity, 1)
        self.assertFalse(decision.strong_identity_signals)

    def test_reusable_templates_do_not_override_distinct_requisitions(self):
        decision = pair(
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", url=None, req="REQ-200"),
        )
        self.assertEqual(decision.description_similarity, 1)
        self.assertEqual(decision.decision, "no_match")

    def test_unknown_location_is_not_a_contradiction(self):
        decision = pair(listing(1, location=None), listing(2, "indeed"))
        self.assertEqual(decision.decision, "match")
        self.assertIn("unknown_city", decision.missing_evidence)
        self.assertNotIn("incompatible_city", decision.contradictory_evidence)

    def test_conflicting_cities_block_automatic_matching(self):
        decision = pair(
            listing(1), listing(2, "indeed", location="Mumbai, Maharashtra, India")
        )
        self.assertEqual(decision.decision, "review")
        self.assertIn("incompatible_city", decision.contradictory_evidence)

    def test_conflicting_countries_block_automatic_matching(self):
        decision = pair(
            listing(1), listing(2, "indeed", location="London, England, United Kingdom")
        )
        self.assertEqual(decision.decision, "review")
        self.assertIn("incompatible_country", decision.contradictory_evidence)

    def test_unparsed_geographic_restrictions_are_not_silently_dropped(self):
        decision = pair(
            listing(1, location="Europe only"), listing(2, "indeed", location=None)
        )
        self.assertEqual(decision.decision, "review")
        self.assertIn(
            "unresolved_geographic_restriction_requires_review",
            decision.inspection_signals,
        )

    def test_employment_conflicts_block_automatic_matching(self):
        decision = pair(listing(1), listing(2, "indeed", employment_type="Contract"))
        self.assertEqual(decision.decision, "review")
        self.assertIn("incompatible_employment_type", decision.contradictory_evidence)

    def test_employer_jd_inspection_blocks_matching(self):
        text = "About the company\nOther Corporation is a leading platform provider."
        decision = pair(
            listing(1, job_description=text), listing(2, "indeed", job_description=text)
        )
        self.assertEqual(decision.decision, "review")
        self.assertTrue(
            any("employer_inspection" in code for code in decision.inspection_signals)
        )

    def test_ambiguous_false_remote_flag_remains_unknown_not_a_conflict(self):
        row = listing(2, "indeed")
        row["raw_source_data"]["payload"] = {"is_remote": False}
        decision = pair(listing(1), row)
        self.assertEqual(decision.decision, "match")
        self.assertNotIn("incompatible_remote_policy", decision.contradictory_evidence)
        self.assertFalse(any("remote_false" in s for s in decision.inspection_signals))

    def test_inspection_without_identity_is_review_not_proof_of_distinct_vacancies(
        self,
    ):
        row = listing(2, "indeed", url=None, location="Europe only")
        decision = pair(listing(1, url=None, location=None), row)
        self.assertEqual(decision.decision, "review")
        self.assertFalse(decision.contradictory_evidence)

    def test_explicit_jd_employer_conflict_blocks_matching(self):
        decision = pair(
            listing(1, job_description="Employer: Other Corporation\n" + DESCRIPTION),
            listing(2, "indeed"),
        )
        self.assertEqual(decision.decision, "review")

    def test_requisition_employer_conflict_blocks_matching(self):
        row = listing(1, req="REQ-100")
        row["raw_source_data"]["requisition_employer"] = "Other Corporation"
        self.assertEqual(
            pair(row, listing(2, "indeed", req="REQ-100")).decision, "review"
        )

    def test_multiple_distinct_direct_urls_require_review(self):
        row = listing(1)
        row["raw_source_data"]["payload"] = {
            "applyUrl": "https://careers.example.test/jobs/REQ-999"
        }
        self.assertEqual(pair(row, listing(2, "indeed")).decision, "review")

    def test_materially_different_descriptions_block_shared_identity(self):
        text = " ".join("differentword" + str(i) for i in range(30))
        decision = pair(listing(1), listing(2, "indeed", job_description=text))
        self.assertEqual(decision.decision, "review")
        self.assertEqual(decision.description_similarity, 0)

    def test_missing_descriptions_do_not_create_false_conflicts(self):
        decision = pair(
            listing(1, job_description=None), listing(2, "indeed", job_description=None)
        )
        self.assertEqual(decision.decision, "match")
        self.assertIsNone(decision.description_similarity)

    def test_far_apart_postings_require_review_for_possible_requisition_reuse(self):
        decision = pair(
            listing(1, posted_at="2025-01-01T00:00:00Z"), listing(2, "indeed")
        )
        self.assertEqual(decision.decision, "review")
        self.assertIn(
            "posting_dates_more_than_180_days_apart", decision.contradictory_evidence
        )

    def test_normalized_description_preserves_original_input(self):
        self.assertEqual(normalize_description("<p>Data &amp; SQL</p>"), "data sql")
        row = listing(1, job_description="<p>Data &amp; SQL</p>")
        self.assertEqual(
            normalize_listing(row).original_source["job_description"],
            row["job_description"],
        )

    def test_pair_decision_includes_original_evidence_and_policy(self):
        decision = pair(listing(1, url=URL + "?utm_source=x"), listing(2, "indeed"))
        self.assertEqual(decision.policy_version, MATCHING_POLICY_VERSION)
        self.assertTrue(decision.reason_codes)
        self.assertTrue(
            any(ev.original_value == URL + "?utm_source=x" for ev in decision.evidence)
        )
        self.assertEqual(decision.left_job_id, str(UUID(int=1)))

    def test_pair_orientation_is_stable(self):
        a, b = normalize_listing(listing(1)), normalize_listing(listing(2, "indeed"))
        self.assertEqual(compare_listings(a, b), compare_listings(b, a))

    def test_complete_consistent_triangle_proposes_one_cluster(self):
        plan = resolve_jobs([listing(1), listing(2, "indeed"), listing(3, "naukri")])
        self.assertEqual(len(plan.clusters), 1)
        self.assertEqual(plan.clusters[0].review_status, "proposed")
        self.assertEqual(plan.unmatched_job_ids, [])

    def test_unsafe_transitive_bridge_is_blocked_without_arbitrary_winner(self):
        rows = [
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", req="REQ-100"),
            listing(3, "naukri"),
        ]
        plan = resolve_jobs(rows)
        self.assertEqual(sum(p.decision == "match" for p in plan.candidate_pairs), 2)
        self.assertEqual(plan.clusters[0].review_status, "requires_review")
        self.assertIn(
            "unsafe_or_ambiguous_transitive_bridge", plan.clusters[0].reason_codes
        )
        self.assertTrue(
            any(
                p.left_job_id == str(UUID(int=1))
                and p.right_job_id == str(UUID(int=3))
                and p.decision == "review"
                for p in plan.candidate_pairs
            )
        )
        self.assertEqual(len(plan.unmatched_job_ids), 3)

    def test_cluster_consistency_also_checks_same_provider_members(self):
        plan = resolve_jobs([listing(1), listing(2, "indeed"), listing(3)])
        self.assertEqual(len(plan.cluster_consistency_checks), 1)
        self.assertEqual(plan.cluster_consistency_checks[0].decision, "match")
        self.assertEqual(plan.clusters[0].review_status, "proposed")

    def test_existing_different_canonical_links_are_preserved_and_reported(self):
        a = listing(1, canonical_job_id=str(UUID(int=1001)))
        b = listing(2, "indeed", canonical_job_id=str(UUID(int=1002)))
        plan = resolve_jobs([a, b])
        self.assertEqual(plan.candidate_pairs[0].decision, "review")
        self.assertEqual(len(plan.existing_link_inconsistencies), 1)
        self.assertEqual(len(plan.existing_canonical_links), 2)
        self.assertFalse(plan.clusters)

    def test_inconsistent_shared_existing_link_is_not_treated_as_match_evidence(self):
        canonical = str(UUID(int=1001))
        plan = resolve_jobs(
            [
                listing(1, url=None, canonical_job_id=canonical),
                listing(
                    2,
                    "indeed",
                    url=None,
                    company="Other Labs",
                    canonical_job_id=canonical,
                ),
            ]
        )
        self.assertTrue(plan.existing_link_inconsistencies)
        self.assertFalse(plan.clusters)

    def test_existing_single_link_is_a_reference_not_a_reassignment(self):
        canonical = str(UUID(int=1001))
        plan = resolve_jobs(
            [listing(1, canonical_job_id=canonical), listing(2, "indeed")]
        )
        cluster = plan.clusters[0]
        self.assertEqual(cluster.existing_canonical_ids, [canonical])
        self.assertEqual(cluster.promotion_status, "not_authorized")
        self.assertTrue(cluster.proposal_id.startswith("vacancy-proposal-"))
        with self.assertRaises(ValueError):
            UUID(cluster.proposal_id)

    def test_canonical_attributes_use_consensus_and_all_source_provenance(self):
        plan = resolve_jobs(
            [
                listing(1, company="EXAMPLE LABS"),
                listing(2, "indeed", company="Example Labs"),
            ]
        )
        cluster = plan.clusters[0]
        self.assertEqual(cluster.proposed_company, "example labs")
        self.assertEqual(
            {ev.job_id for ev in cluster.field_provenance["company"]},
            set(cluster.member_job_ids),
        )
        self.assertIsNone(cluster.supported_attributes["visa_sponsorship"])
        self.assertNotIn("is_active", cluster.supported_attributes)

    def test_incompatible_salary_packages_are_never_combined(self):
        a = listing(1, "indeed")
        c = listing(3, "indeed")
        for row, low, high, currency in (
            (a, 100000, 200000, "USD"),
            (c, 300000, 400000, "EUR"),
        ):
            row["raw_source_data"]["payload"] = {
                "min_amount": low,
                "max_amount": high,
                "currency": currency,
                "interval": "annual",
                "salary_source": "employer",
            }
        plan = resolve_jobs([a, listing(2), c])
        self.assertEqual(plan.clusters[0].review_status, "requires_review")
        for name in ("salary_min", "salary_max", "currency"):
            self.assertIsNone(plan.clusters[0].supported_attributes[name])
            self.assertIn(name, plan.clusters[0].conflicting_fields)

    def test_is_active_is_not_used_as_verified_availability(self):
        plan = resolve_jobs(
            [listing(1, is_active=False), listing(2, "indeed", is_active=True)]
        )
        self.assertEqual(plan.candidate_pairs[0].decision, "match")
        self.assertNotIn("is_active", plan.clusters[0].supported_attributes)

    def test_stable_results_under_every_input_order(self):
        rows = [
            listing(1, url=None, req="REQ-100"),
            listing(2, "indeed", req="REQ-100"),
            listing(3, "naukri"),
        ]
        outputs = [
            resolve_jobs(list(order)).model_dump_json() for order in permutations(rows)
        ]
        self.assertEqual(len(set(outputs)), 1)

    def test_original_rows_and_nested_metadata_are_not_mutated(self):
        rows = [listing(1), listing(2, "indeed")]
        before = copy.deepcopy(rows)
        plan = resolve_jobs(rows)
        self.assertEqual(rows, before)
        plan.listings[0].original_source["raw_source_data"]["mutated_result"] = True
        self.assertEqual(rows, before)

    def test_singleton_and_unrelated_sources_remain_unmatched(self):
        rows = [
            listing(1, url=None),
            listing(2, "indeed", url=None, company="Other Labs"),
        ]
        plan = resolve_jobs(rows)
        self.assertFalse(plan.clusters)
        self.assertEqual(len(plan.unmatched_job_ids), 2)

    def test_unsupported_source_is_reported_without_selecting_replacement(self):
        plan = resolve_jobs([listing(1, source="unknown"), listing(2, "indeed")])
        self.assertEqual(plan.source_job_count, 2)
        self.assertEqual(plan.rejected_inputs[0]["reason_code"], "unsupported_source")
        self.assertEqual(len(plan.listings), 1)

    def test_duplicate_input_job_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            resolve_jobs([listing(1), listing(1, "indeed")])

    def test_source_fetch_counts_first_limits_rows_and_preserves_stable_order(self):
        backend = FakeGraphQL(
            [listing(2, "indeed"), listing(1)], {"linkedin": 101, "indeed": 100}
        )
        data = fetch_dataset(backend, limit=2)
        self.assertEqual(backend.calls[0][0], COUNT_QUERY)
        self.assertTrue(data["partial_dataset"])
        self.assertEqual(backend.calls[1], (SOURCE_QUERY, {"limit": 2}))
        self.assertTrue(set(MATCHING_FIELDS).issubset(data["jobs"][0]))
        self.assertNotIn("structured_extraction", SOURCE_QUERY)

    def test_unknown_source_counts_are_not_dropped(self):
        backend = FakeGraphQL([listing(1)], {"linkedin": 1, "other": 2})
        self.assertEqual(fetch_dataset(backend)["source_counts"]["other"], 2)

    def test_source_fetch_cannot_exceed_200(self):
        for value in (201, 0, -1, True):
            with self.assertRaises(ValueError):
                fetch_dataset(Mock(), limit=value)

    def test_canonical_schema_mapping_uses_only_inspected_fields_and_excludes_activity(
        self,
    ):
        mapping = canonical_schema_mapping(
            {
                "canonical": {
                    "fields": [
                        {"name": name}
                        for name in (
                            "id",
                            "company",
                            "job_title",
                            "country",
                            "is_active",
                        )
                    ]
                }
            }
        )
        self.assertEqual(mapping["field_mapping"]["company"], "company")
        self.assertEqual(mapping["field_mapping"]["title"], "job_title")
        self.assertIsNone(mapping["field_mapping"]["salary_min"])
        self.assertIn("is_active", mapping["excluded_promotion_fields"])
        self.assertEqual(
            canonical_schema_mapping({})["status"], "not_inspected_or_inaccessible"
        )

    def test_live_composition_is_injected_and_never_calls_ollama_or_mutations(self):
        backend = FakeGraphQL([listing(1), listing(2, "indeed")])
        ollama = Mock(side_effect=AssertionError("Ollama prohibited"))
        fake_app = SimpleNamespace(call_nhost_graphql=backend, call_ollama=ollama)
        with (
            patch.dict("sys.modules", {"main": fake_app}),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(cli(["--live"]), 0)
        self.assertEqual(
            json.loads(output.getvalue())["plan"]["clusters"][0]["review_status"],
            "proposed",
        )
        ollama.assert_not_called()
        self.assertTrue(all(query.startswith("query ") for query, _ in backend.calls))

    def test_offline_cli_requires_no_application_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "jobs.json"
            path.write_text(json.dumps([listing(1), listing(2, "indeed")]))
            with (
                patch.dict("sys.modules", {"main": None}),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(cli(["--input-json", str(path)]), 0)
            self.assertEqual(len(json.loads(output.getvalue())["plan"]["clusters"]), 1)


if __name__ == "__main__":
    unittest.main()
