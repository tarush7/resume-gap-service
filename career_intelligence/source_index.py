"""Batch-local evidence IDs backed by exact original document coordinates."""
import json
import re
from dataclasses import dataclass

from .contracts import SourceDocument, SourceEvidence
from .extraction_planner import ExtractionBatch

# Recognize common Markdown and plain-text bullet markers. This is deliberately
# structural, not sentence splitting or semantic classification.
_BOUNDARY = re.compile(r"^[ \t]*(?:[-+*•▪◦‣]\s+|\d+[.)]\s+|#{1,6}\s+)")


@dataclass(frozen=True)
class IndexedSource:
    source_id: str
    section: str
    evidence: SourceEvidence


@dataclass(frozen=True)
class SourceIndex:
    batch_id: str
    blocks: tuple[IndexedSource, ...]

    def resolve(self, source_id: str) -> SourceEvidence:
        for block in self.blocks:
            if block.source_id == source_id:
                return block.evidence
        raise ValueError(f"Unknown source ID in {self.batch_id}: {source_id}")

    def render_source(self) -> str:
        """Only send necessary metadata; never ask the model to calculate offsets."""
        return json.dumps(
            {b.source_id: {"section": b.section, "text": b.evidence.quote}
             for b in self.blocks},
            ensure_ascii=False, separators=(",", ":"),
        )


def _block_spans(text: str) -> list[tuple[int, int]]:
    """Partition nonblank lines into paragraph/bullet spans; skip blank separators.

    Ordinary continuation lines stay with their current block. Each block is
    an exact substring, retaining internal newlines and Unicode characters.
    """
    spans = []
    start = None
    end = 0
    pos = 0
    for line in text.splitlines(keepends=True):
        if not line.strip():
            if start is not None:
                spans.append((start, end))
                start = None
        else:
            if start is not None and _BOUNDARY.match(line):
                spans.append((start, end))
                start = None
            if start is None:
                start = pos
            # End before the line separator, but preserve spaces and internal
            # newline characters. splitlines recognizes Unicode separators too.
            end = pos + len(line.rstrip("\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"))
        pos += len(line)
    if start is not None:
        spans.append((start, end))
    # Gaps are only whitespace; fail closed if the algorithm ever drops text.
    previous = 0
    for a, b in spans:
        if not (previous <= a < b <= len(text)) or text[previous:a].strip():
            raise ValueError("Source indexing omitted or overlapped text")
        previous = b
    if text[previous:].strip():
        raise ValueError("Source indexing omitted trailing text")
    return spans


def build_source_index(document: SourceDocument, batch: ExtractionBatch) -> SourceIndex:
    """Index each planned slice without changing the document or the plan.

    IDs are local to the batch. Recovery must retain the original IDs when
    selecting subsets of blocks, rather than generating new IDs.
    """
    chunks = {c.chunk_id: c for c in document.chunks}
    blocks = []
    previous_end = None
    for part in batch.slices:
        chunk = chunks.get(part.chunk_id)
        if (chunk is None or part.section != chunk.section
                or not (chunk.start_pos <= part.start_pos < part.end_pos <= chunk.end_pos)
                or document.text[part.start_pos:part.end_pos] != part.text
                or (previous_end is not None and previous_end != part.start_pos)):
            raise ValueError("Invalid or noncontiguous planned source slice")
        previous_end = part.end_pos
        for a, b in _block_spans(part.text):
            evidence = SourceEvidence(
                document_id=document.document_id, chunk_id=part.chunk_id,
                quote=part.text[a:b], start_pos=part.start_pos + a,
                end_pos=part.start_pos + b,
            )
            evidence.validate_against(chunk)
            blocks.append(IndexedSource(f"S{len(blocks)+1:03d}", part.section, evidence))
    if not blocks:
        raise ValueError("Batch has no nonblank source blocks")
    return SourceIndex(batch.batch_id, tuple(blocks))
