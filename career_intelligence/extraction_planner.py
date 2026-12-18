"""Deterministic, lossless planning; no model calls or persistence."""
import json
import math
from dataclasses import dataclass
from typing import Callable

from .contracts import DocumentChunk, SourceDocument

TokenCounter = Callable[[str], int]
Splitter = Callable[[str, int, TokenCounter], list[tuple[int, int]]]


def estimate_tokens(text: str) -> int:
    """Heuristic, not the Qwen tokenizer. Calibrate against runtime counts."""
    return math.ceil(len(text.encode('utf-8')) / 3)


@dataclass(frozen=True)
class PlannerConfig:
    context_tokens: int = 8192
    prompt_reserve: int = 1200
    output_reserve: int = 3072
    safety_reserve: int = 512
    workload_cap: int = 1400

    @property
    def batch_budget(self) -> int:
        values = (self.context_tokens, self.prompt_reserve, self.output_reserve,
                  self.safety_reserve, self.workload_cap)
        if any(type(v) is not int or v <= 0 for v in values):
            raise ValueError('Budget values must be positive integers')
        budget = min(self.workload_cap, self.context_tokens - self.prompt_reserve
                     - self.output_reserve - self.safety_reserve)
        if budget <= 0:
            raise ValueError('No available source budget')
        return budget


@dataclass(frozen=True)
class SourceSlice:
    chunk_id: str
    section: str
    start_pos: int
    end_pos: int
    text: str


@dataclass(frozen=True)
class ExtractionBatch:
    batch_id: str
    slices: tuple[SourceSlice, ...]
    tasks: tuple[str, ...]
    estimated_source_tokens: int

    def render_source(self) -> str:
        return render_source(self.slices)


def render_source(slices: tuple[SourceSlice, ...]) -> str:
    # Include metadata and JSON escaping in the measured source budget.
    return json.dumps([{'chunk_id': s.chunk_id, 'section': s.section,
                        'start_pos': s.start_pos, 'end_pos': s.end_pos,
                        'text': s.text} for s in slices], ensure_ascii=False,
                      separators=(',', ':'))


def semantic_offsets(text: str, size: int, counter: TokenCounter) -> list[tuple[int, int]]:
    import semchunk
    chunks, offsets = semchunk.chunkerify(counter, size)(text, offsets=True)
    if len(chunks) != len(offsets) or any(text[a:b] != c for c, (a,b) in zip(chunks, offsets)):
        raise ValueError('Invalid semchunk offsets')
    return list(offsets)


def _slice(chunk: DocumentChunk, a: int, b: int) -> SourceSlice:
    return SourceSlice(chunk.chunk_id, chunk.section, chunk.start_pos+a,
                       chunk.start_pos+b, chunk.text[a:b])


def _split_chunk(chunk: DocumentChunk, budget: int, counter: TokenCounter,
                 splitter: Splitter) -> list[SourceSlice]:
    whole = _slice(chunk, 0, len(chunk.text))
    if counter(render_source((whole,))) <= budget:
        return [whole]
    # Semchunk omits separating whitespace. Restore it by using adjacent
    # offsets to partition the original text, not by joining its strings.
    size = budget - counter(render_source((_slice(chunk, 0, 0),)))
    while size > 0:
        offsets = splitter(chunk.text, size, counter)
        last = 0
        for a, b in offsets:
            if not (last <= a < b <= len(chunk.text)) or chunk.text[last:a].strip():
                raise ValueError('Splitter omitted or overlapped non-whitespace source')
            last = b
        if not offsets or chunk.text[last:].strip():
            raise ValueError('Splitter omitted source')
        starts = [0] + [a for a, _ in offsets[1:]] + [len(chunk.text)]
        parts = [_slice(chunk, a, b) for a,b in zip(starts, starts[1:])]
        if all(counter(render_source((p,))) <= budget for p in parts):
            return parts
        size = size // 2
    raise ValueError(f'Cannot fit source chunk {chunk.chunk_id} within budget')


def plan_extraction(document: SourceDocument, config: PlannerConfig = PlannerConfig(),
                    *, counter: TokenCounter = estimate_tokens,
                    splitter: Splitter = semantic_offsets) -> list[ExtractionBatch]:
    budget = config.batch_budget
    # The planner expects the contiguous, lossless output of document processing.
    pos = 0
    for chunk in document.chunks:
        if chunk.start_pos != pos or document.text[pos:chunk.end_pos] != chunk.text:
            raise ValueError('Source chunks must partition the original document')
        pos = chunk.end_pos
    if pos != len(document.text):
        raise ValueError('Source chunks do not cover the document')
    tasks = ('skills', 'experience', 'requirements') if document.document_type == 'job_description' else ('skills', 'activities', 'facts')
    parts = [p for c in document.chunks for p in _split_chunk(c, budget, counter, splitter)]
    # When a whole document fits, preserve single-pass behaviour. Otherwise,
    # isolate responsibility sections from unrelated sections and pack adjacent
    # source blocks. All tasks stay enabled; headings are not exclusion rules.
    if counter(render_source(tuple(parts))) <= budget:
        groups = [tuple(parts)]
    else:
        groups = []
        pending: tuple[SourceSlice, ...] = ()
        for part in parts:
            boundary = pending and ((pending[-1].section == 'responsibilities') != (part.section == 'responsibilities'))
            if pending and (boundary or counter(render_source(pending + (part,))) > budget):
                groups.append(pending)
                pending = ()
            pending += (part,)
        if pending:
            groups.append(pending)
    return [ExtractionBatch(f'{document.document_id}:batch:{i:04d}', group,
                            tasks, counter(render_source(group)))
            for i, group in enumerate(groups, 1)]
