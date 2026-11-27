"""Local single-job composition root. Preview by default; never a web endpoint."""

from __future__ import annotations

import argparse
import json
import os
import sys
from uuid import UUID

from job_intelligence.cache import ExtractionConfiguration, ModelIdentity
from job_intelligence.processing import process_job
from job_intelligence.repository import JobRepository, RepositoryError


def parser():
    command = argparse.ArgumentParser(
        description="Preview one job. --save explicitly requests guarded preview persistence, never canonical promotion."
    )
    command.add_argument("--job-id", required=True, type=UUID)
    command.add_argument(
        "--force-refresh",
        action="store_true",
        help="Bypass cache without bypassing persistence policy.",
    )
    command.add_argument(
        "--allow-partial-cache",
        action="store_true",
        help="Reuse completed evidence-valid partial previews without new LLM fields; all identity and integrity checks still apply.",
    )
    command.add_argument(
        "--save",
        action="store_true",
        help="Explicitly authorize one guarded database mutation if eligible.",
    )
    command.add_argument(
        "--model-digest",
        help="Previously verified and deployment-pinned SHA-256 model digest; tags are not resolved by this command.",
    )
    command.add_argument(
        "--deployment-fingerprint",
        help="Explicit immutable deployment revision covering the pinned model. Required for trusted reuse if no digest is established.",
    )
    return command


def main(argv=None, *, graphql_call=None, ollama_call=None, model_name=None):
    args = parser().parse_args(argv)
    # Import the existing application only at the composition boundary, after
    # parsing. --help never loads credentials or makes network requests.
    if graphql_call is None or ollama_call is None or model_name is None:
        import main as application

        graphql_call = application.call_nhost_graphql
        ollama_call = application.call_ollama
        model_name = application.OLLAMA_MODEL
    try:
        identity = ModelIdentity(
            name=model_name,
            digest=args.model_digest or os.environ.get("JOB_INTELLIGENCE_MODEL_DIGEST"),
            deployment_fingerprint=args.deployment_fingerprint
            or os.environ.get("JOB_INTELLIGENCE_DEPLOYMENT_FINGERPRINT"),
        )
        outcome = process_job(
            args.job_id,
            repository=JobRepository(graphql_call),
            ollama_call=ollama_call,
            configuration=ExtractionConfiguration(identity),
            force_refresh=args.force_refresh,
            save=args.save,
            allow_partial_cache=args.allow_partial_cache,
        )
    except (RepositoryError, ValueError, TypeError) as error:
        print(
            json.dumps(
                {
                    "error": error.code
                    if isinstance(error, RepositoryError)
                    else "invalid_configuration_or_input"
                }
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(outcome.to_dict(), ensure_ascii=False, allow_nan=False))
    return (
        3
        if args.save and outcome.persistence.status not in {"saved", "already_stored"}
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
