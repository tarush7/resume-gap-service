"""Read-only dedupe CLI. Existing GraphQL transport is injected at the boundary."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from job_intelligence.entity_resolution import resolve_jobs
from job_intelligence.schemas import JobExtractionInput

COUNT_QUERY = """query DedupeSourceCounts {
  total: jobs_aggregate { aggregate { count } }
  linkedin: jobs_aggregate(where: {source: {_eq: "linkedin"}}) { aggregate { count } }
  indeed: jobs_aggregate(where: {source: {_eq: "indeed"}}) { aggregate { count } }
  naukri: jobs_aggregate(where: {source: {_eq: "naukri"}}) { aggregate { count } }
  sources: jobs(distinct_on: [source], order_by: [{source: asc}]) { source }
}"""
MATCHING_FIELDS = (*JobExtractionInput.model_fields, "canonical_job_id", "updated_at")
SOURCE_QUERY = (
    "query DedupeSourceSnapshot($limit: Int!) { jobs(limit: $limit, order_by: [{id: asc}]) {\n"
    + "\n".join(MATCHING_FIELDS)
    + "\n} }"
)
SCHEMA_QUERY = """query DedupeCanonicalSchema {
  canonical: __type(name: "canonical_jobs") {
    name fields { name type { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name } } } } } }
  }
  jobs: __type(name: "jobs") {
    name fields { name type { kind name ofType { kind name } } }
  }
}"""


def canonical_schema_mapping(schema):
    """A field-name proposal for inspection, never a production write payload."""
    canonical = schema.get("canonical") if isinstance(schema, dict) else None
    if not isinstance(canonical, dict) or not isinstance(canonical.get("fields"), list):
        return {"status": "not_inspected_or_inaccessible", "field_mapping": {}}
    names = {field["name"] for field in canonical["fields"]}
    aliases = {
        "company": ("company", "company_name"),
        "title": ("title", "job_title"),
        "seniority": ("seniority", "seniority_level"),
    }
    fields = (
        "company",
        "title",
        "seniority",
        "city",
        "country",
        "remote_policy",
        "salary_min",
        "salary_max",
        "currency",
        "employment_type",
        "skills",
        "visa_sponsorship",
        "posted_date",
    )
    mapping = {
        field: next(
            (name for name in aliases.get(field, (field,)) if name in names), None
        )
        for field in fields
    }
    return {
        "status": "inspected_name_mapping_only",
        "field_mapping": mapping,
        "unmapped_fields": [
            field for field, target in mapping.items() if target is None
        ],
        "excluded_promotion_fields": sorted(
            names - {name for name in mapping.values() if name}
        ),
        "notice": "Names only; constraints, types, promotion and existing canonical values still require separate persistence design.",
    }


def _count(data, alias):
    try:
        count = data[alias]["aggregate"]["count"]
    except (KeyError, TypeError):
        raise ValueError("source_count_contract_invalid") from None
    if type(count) is not int or count < 0:
        raise ValueError("source_count_contract_invalid")
    return count


def fetch_dataset(graphql_call, *, limit=200):
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("record_limit_must_be_1_to_200")
    counts = graphql_call(COUNT_QUERY, {})
    total = _count(counts, "total")
    by_source = {key: _count(counts, key) for key in ("linkedin", "indeed", "naukri")}
    actual_sources = counts.get("sources")
    if not isinstance(actual_sources, list) or any(
        not isinstance(r, dict) or not isinstance(r.get("source"), str)
        for r in actual_sources
    ):
        raise ValueError("source_count_contract_invalid")
    others = sorted({r["source"] for r in actual_sources} - set(by_source))
    if others:
        query = (
            "query DedupeAdditionalSourceCounts("
            + ", ".join(f"$s{i}: String!" for i in range(len(others)))
            + ") { "
        )
        query += (
            " ".join(
                f"c{i}: jobs_aggregate(where: "
                + "{source: {_eq: $s"
                + str(i)
                + "}}) { aggregate { count } }"
                for i in range(len(others))
            )
            + " }"
        )
        additional = graphql_call(
            query, {f"s{i}": value for i, value in enumerate(others)}
        )
        by_source.update(
            {value: _count(additional, f"c{i}") for i, value in enumerate(others)}
        )
    if sum(by_source.values()) != total:
        raise ValueError("inconsistent_source_count_snapshot")
    data = graphql_call(SOURCE_QUERY, {"limit": limit})
    rows = data.get("jobs")
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("bounded_jobs_projection_invalid")
    if any(
        not isinstance(row, dict) or not set(MATCHING_FIELDS).issubset(row)
        for row in rows
    ):
        raise ValueError("matching_projection_incomplete")
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids) or ids != sorted(ids):
        raise ValueError("source_snapshot_order_or_identity_invalid")
    schema = graphql_call(SCHEMA_QUERY, {})
    return {
        "source_counts": dict(sorted(by_source.items())),
        "total_jobs_at_count": total,
        "records_fetched": len(rows),
        "record_limit": limit,
        "selection_policy": "jobs ordered by id ascending, first limit rows, maximum 200",
        "partial_dataset": total > len(rows),
        "jobs": rows,
        "schema": schema,
        "snapshot_note": "Counts and source fetch are separate read-only requests; concurrent external edits are not excluded.",
    }


def parser():
    command = argparse.ArgumentParser(
        description="Preview deterministic cross-source vacancy relationships. Never writes or calls Ollama."
    )
    mode = command.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--input-json", type=Path, help="Saved list of jobs or object with jobs key."
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Use the existing configured read-only GraphQL transport.",
    )
    command.add_argument("--limit", type=int, default=200)
    command.add_argument(
        "--output", type=Path, help="Local JSON artifact; otherwise stdout."
    )
    return command


def main(argv=None, *, graphql_call=None):
    args = parser().parse_args(argv)
    try:
        if args.live:
            if graphql_call is None:
                import main as application

                graphql_call = application.call_nhost_graphql
            dataset = fetch_dataset(graphql_call, limit=args.limit)
            rows = dataset["jobs"]
        else:
            value = json.loads(args.input_json.read_text())
            rows = value["jobs"] if isinstance(value, dict) else value
            dataset = {"mode": "saved_input", "schema_verified": False}
            if not isinstance(rows, list) or len(rows) > 200:
                raise ValueError("saved_input_requires_at_most_200_rows")
        plan = resolve_jobs(rows)
        payload = {
            "dataset": dataset,
            "plan": plan.model_dump(mode="json"),
            "canonical_schema_mapping": canonical_schema_mapping(
                dataset.get("schema", {})
            ),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(text)
        else:
            print(text, end="")
        return 0
    except Exception as error:  # noqa: BLE001 -- sanitize transport failures at the CLI boundary
        # Do not expose credentials, provider error bodies or private addresses.
        print(
            json.dumps(
                {"error": "dedupe_preview_failed", "error_class": type(error).__name__}
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
