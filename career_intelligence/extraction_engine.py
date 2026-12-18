"""Synchronous JD extraction, evidence verification, and semantic findings."""
import json
import time
from dataclasses import dataclass, replace
from typing import Callable, Literal

import httpx
from pydantic import ValidationError

from .contracts import SourceDocument, SourceEvidence
from .extraction_planner import PlannerConfig, plan_extraction
from .extraction_transport import (
    ExperienceResult, FactsResult, GroupedExtractionResult, PreparedRequest, StrictModel,
    prepare_requests,
)
from .response_protocol import parse_complete_response
from .semantic_validation import (
    DegreeExperienceRule, SemanticFinding, validate_degree_experience, validate_grouped_result,
)
from .source_index import SourceIndex, build_source_index

Sender = Callable[[dict], dict]
Status = Literal['accepted', 'truncated', 'invalid_response', 'invalid_reference', 'transport_error']

RECOVERY_PASSES = (
    ('facts', FactsResult,
     'Extract grounded skills, prior roles, responsibilities, education, certifications '
     'and other non-duration facts. Preserve required/preferred and any_of/all_of logic. '
     'Use the original source IDs. Return only the facts JSON object.'),
    ('experience', ExperienceResult,
     'Extract grounded quantified candidate experience. Preserve duration, scope, '
     'subjects, required/preferred and any_of/all_of logic. Exclude company age and '
     'durations already listed in degree_experience. Use the original source IDs. '
     'Return only the experience JSON object.'),
)


def _experience_in_facts(error: ValidationError) -> bool:
    return any(
        item['loc'][:1] == ('facts',)
        and item['loc'][-1] == 'kind'
        and item.get('input') == 'experience'
        for item in error.errors()
    )


@dataclass(frozen=True)
class Attempt:
    request_id: str
    source_ids: tuple[str, ...]
    status: Status
    seconds: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    done_reason: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class AcceptedRequest:
    request: PreparedRequest
    result: GroupedExtractionResult
    semantic_findings: tuple[SemanticFinding, ...] = ()

    def resolve(self, source_id: str) -> SourceEvidence:
        return self.request.index.resolve(source_id)


@dataclass(frozen=True)
class ExtractionRun:
    document_id: str
    model: str
    initial_requests: int
    attempts: tuple[Attempt, ...]
    accepted: tuple[AcceptedRequest, ...]
    unresolved_request_ids: tuple[str, ...]
    degree_experience: tuple[DegreeExperienceRule, ...] = ()

    @property
    def structurally_complete(self) -> bool:
        return not self.unresolved_request_ids


def make_ollama_sender(base_url: str, timeout: float = 600) -> Sender:
    """Return a synchronous sender for an explicitly configured Ollama URL."""
    url = base_url.rstrip('/') + '/api/chat'

    def send(payload: dict) -> dict:
        response = httpx.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    return send


def extract_job(document: SourceDocument, send: Sender, *,
                config: PlannerConfig = PlannerConfig(),
                model: str = 'qwen3.5:9b', max_split_depth: int = 1) -> ExtractionRun:
    """Preflight requests and check experience and roles after evidence validation.

    Truncated requests may split. Experience inside facts triggers one focused
    retry per section. Other failures remain visible in the run.
    Semantic findings accompany structurally accepted responses. All initial
    requests are prepared before inference, and splits retain original source IDs.
    """
    if document.document_type != 'job_description':
        raise ValueError('V1 engine supports job descriptions only')
    if type(max_split_depth) is not int or not 0 <= max_split_depth <= 2:
        raise ValueError('max_split_depth must be between 0 and 2')
    initial = [r for batch in plan_extraction(document, config)
               for r in prepare_requests(build_source_index(document, batch), config)]
    degree_experience = tuple(
        rule for request in initial for block in request.index.blocks
        if (rule := validate_degree_experience(block.evidence)) is not None
    )
    attempts = []
    accepted = []
    unresolved = []

    def execute(request: PreparedRequest, depth: int,
                schema: type[StrictModel] = GroupedExtractionResult) -> None:
        payload = {
            'model': model, 'messages': request.messages(),
            'format': json.loads(request.schema_json), 'stream': False,
            'keep_alive': '5m',
            'options': {'temperature': 0, 'seed': 42,
                        'num_ctx': config.context_tokens,
                        'num_predict': config.output_reserve},
        }
        if model.startswith('qwen3.5'):
            payload['think'] = False
        started = time.perf_counter()
        reason = None
        input_tokens = output_tokens = None
        error = None
        parsed = None
        mixed_sections = False
        try:
            response = send(payload)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            status = 'transport_error'
            error = str(exc)
        else:
            try:
                if not isinstance(response, dict):
                    raise ValueError('Response must be an object')
                reason = response.get('done_reason')
                input_tokens = response.get('prompt_eval_count')
                output_tokens = response.get('eval_count')
                if reason == 'length':
                    status = 'truncated'
                    error = 'Output limit exhausted'
                else:
                    if response.get('done') is not True:
                        raise ValueError('Ollama did not report completion')
                    raw = response['message']['content']
                    if not isinstance(raw, str):
                        raise ValueError('Response content must be text')
                    result = parse_complete_response(raw, reason, schema)
                    parsed = GroupedExtractionResult(
                        facts=getattr(result, 'facts', []),
                        experience=getattr(result, 'experience', []),
                    )
                    status = 'accepted'
                    for item in parsed.facts + parsed.experience:
                        try:
                            evidence = request.index.resolve(item.source_id)
                            document.validate_evidence(evidence)
                        except ValueError as exc:
                            status = 'invalid_reference'
                            error = str(exc)
                            break
            except (KeyError, TypeError, ValueError) as exc:
                status = 'invalid_response'
                error = str(exc)
                mixed_sections = (
                    schema is GroupedExtractionResult
                    and isinstance(exc, ValidationError)
                    and _experience_in_facts(exc)
                )
        attempts.append(Attempt(request.request_id,
                                tuple(b.source_id for b in request.index.blocks),
                                status, time.perf_counter() - started,
                                input_tokens, output_tokens, reason, error))
        if status == 'accepted':
            findings = validate_grouped_result(parsed, request.index.resolve)
            accepted.append(AcceptedRequest(request, parsed, tuple(findings)))
            return
        if mixed_sections:
            focused = []
            try:
                for name, focused_schema, instructions in RECOVERY_PASSES:
                    child, = prepare_requests(
                        request.index, config, instructions=instructions, schema=focused_schema,
                    )
                    focused.append((replace(child, request_id=f'{request.request_id}:{name}'),
                                    focused_schema))
            except ValueError:
                unresolved.append(request.request_id)
                return
            for child, focused_schema in focused:
                execute(child, depth, focused_schema)
            return
        if (status == 'truncated' and schema is GroupedExtractionResult
                and depth < max_split_depth and len(request.index.blocks) > 1):
            blocks = request.index.blocks
            middle = len(blocks) // 2
            children = []
            for part in (blocks[:middle], blocks[middle:]):
                children.extend(prepare_requests(SourceIndex(request.index.batch_id, part), config,
                                                 instructions=request.instructions))
            for i, child in enumerate(children, 1):
                execute(replace(child, request_id=f'{request.request_id}:split:{i}'), depth + 1)
            return
        unresolved.append(request.request_id)

    for request in initial:
        execute(request, 0)
    return ExtractionRun(document.document_id, model, len(initial), tuple(attempts),
                         tuple(accepted), tuple(unresolved), degree_experience)
