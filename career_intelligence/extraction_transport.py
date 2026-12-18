"""JD inference transport and budget preflight; no network or persistence."""
import json
from dataclasses import dataclass
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from .degree_pathways import degree_pathways
from .extraction_planner import PlannerConfig, estimate_tokens
from .source_index import IndexedSource, SourceIndex

Level = Literal['required', 'preferred', 'unspecified']
Relation = Literal['all_of', 'any_of', 'unspecified']
Name = str


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class FactGroup(StrictModel):
    source_id: str = Field(min_length=1)
    kind: Literal['skill', 'role', 'responsibility', 'education', 'certification', 'other']
    level: Level
    relation: Relation
    names: list[Name] = Field(min_length=1)


class ExperienceGroup(StrictModel):
    source_id: str = Field(min_length=1)
    scope: Literal['overall', 'role', 'domain', 'skill', 'unspecified']
    level: Level
    duration: str = Field(min_length=1)
    relation: Relation
    subjects: list[Name]


class GroupedExtractionResult(StrictModel):
    facts: list[FactGroup]
    experience: list[ExperienceGroup]


class FactsResult(StrictModel):
    facts: list[FactGroup]


class ExperienceResult(StrictModel):
    experience: list[ExperienceGroup]


INSTRUCTIONS = """Extract career intelligence from indexed source blocks.
Group distinct facts sharing source, kind, level and logical relation.
Return individual skill names in names arrays. Separate prior roles from skills.
Extract skills and responsibilities independently, even from the same source.
Use any_of for alternatives, all_of only when all members are required,
and unspecified otherwise. Do not infer mandatory skills from duties.
Extract explicitly quantified candidate experience separately, even if the same
source has skill groups. Preserve shared duration and alternative subjects.
degree_experience rows show [degree, duration] alternatives already captured
from their source. Do not repeat those durations as flat experience groups.
Ignore company age and other non-candidate durations. Use the supplied source IDs.
Do not reproduce evidence text or invent facts. Do not extract headings alone.
Return one JSON object matching the schema, without Markdown or prose."""


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def render_compact_source(index: SourceIndex) -> str:
    """Group consecutive blocks by section, keeping batch-local IDs unchanged."""
    groups = []
    for block in index.blocks:
        if not groups or groups[-1]['section'] != block.section:
            groups.append({'section': block.section, 'blocks': {}})
        group = groups[-1]['blocks']
        if block.source_id in group:
            raise ValueError('Duplicate source ID')
        group[block.source_id] = block.evidence.quote
        parsed = degree_pathways(block.evidence.quote)
        if parsed:
            _, pathways = parsed
            groups[-1].setdefault("degree_experience", {})[block.source_id] = [
                [path.degree or "equivalent experience", path.duration_text]
                for path in pathways
            ]
    return _json(groups)


@dataclass(frozen=True)
class PreparedRequest:
    request_id: str
    index: SourceIndex
    source: str
    instructions: str
    schema_json: str
    estimated_source_tokens: int
    estimated_input_tokens: int

    def messages(self) -> list[dict[str, str]]:
        return [{'role': 'system', 'content': self.instructions},
                {'role': 'user', 'content': 'SCHEMA:\n' + self.schema_json
                 + '\nSOURCE BLOCKS:\n' + self.source}]


def prepare_requests(index: SourceIndex, config: PlannerConfig = PlannerConfig(),
                     *, instructions: str = INSTRUCTIONS,
                     schema: type[StrictModel] = GroupedExtractionResult,
                     counter: Callable[[str], int] = estimate_tokens) -> list[PreparedRequest]:
    """Repack only if final serialized input exceeds an estimated budget.

    Preserve the parent index and IDs. Each request has its own allowed subset.
    An indivisible oversized block fails explicitly rather than being omitted.
    The counter is a heuristic, not model-specific tokenization.
    """
    budget = config.batch_budget
    if not index.blocks or len({b.source_id for b in index.blocks}) != len(index.blocks):
        raise ValueError('Empty index or duplicate source IDs')
    schema_json = _json(schema.model_json_schema())
    requests = []

    def make(blocks: tuple[IndexedSource, ...]) -> PreparedRequest:
        sub = SourceIndex(index.batch_id, blocks)
        source = render_compact_source(sub)
        request_id = f'{index.batch_id}:request:{len(requests)+1:04d}'
        user = 'SCHEMA:\n' + schema_json + '\nSOURCE BLOCKS:\n' + source
        messages = [{'role': 'system', 'content': instructions},
                    {'role': 'user', 'content': user}]
        return PreparedRequest(request_id, sub, source, instructions, schema_json,
                               counter(source), counter(_json(messages)))

    def fits(request: PreparedRequest) -> bool:
        return (request.estimated_source_tokens <= budget and
                request.estimated_input_tokens + config.output_reserve
                + config.safety_reserve <= config.context_tokens)

    whole = make(index.blocks)
    if fits(whole):
        return [whole]
    pending: tuple[IndexedSource, ...] = ()
    for block in index.blocks:
        candidate = make(pending + (block,))
        if fits(candidate):
            pending += (block,)
            continue
        if pending:
            requests.append(make(pending))
        pending = (block,)
        if not fits(make(pending)):
            raise ValueError(f'Indexed block cannot fit: {index.batch_id}/{block.source_id}')
    if pending:
        requests.append(make(pending))
    return requests
