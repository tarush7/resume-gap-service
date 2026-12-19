"""Expand a retrieved fragment within a single original résumé bullet."""

import hashlib
import re

from .contracts import ResumeIntelligence, SourceEvidence
from .document_processing import RESUME_HEADINGS
from .extraction_planner import ExtractionBatch, SourceSlice
from .source_index import IndexedSource, build_source_index


BULLET = re.compile(r"^[ \t]*(?:[-+*•▪◦‣]|\d+[.)])\s+")
BREAK = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
HEADING = re.compile(r"^(?:#|\*\*|[A-Z][\w /&-]{0,54}:$)")


KNOWN_HEADINGS = {h for names in RESUME_HEADINGS.values() for h in names}


def _heading(line: str) -> bool:
    return bool(HEADING.match(line) or line.rstrip(":").casefold() in KNOWN_HEADINGS)


def resume_blocks(resume: ResumeIntelligence) -> tuple[IndexedSource, ...]:
    document = resume.document
    slices = tuple(SourceSlice(c.chunk_id, c.section, c.start_pos, c.end_pos, c.text)
                   for c in document.chunks)
    batch = ExtractionBatch(f"{resume.resume_version}:retrieval", slices, (), 0)
    return build_source_index(document, batch).blocks


def fingerprint(resume: ResumeIntelligence) -> str:
    return hashlib.sha256(resume.document.text.encode("utf-8")).hexdigest()


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def _bullet_end(quote: str, indent: int) -> int:
    # PDF text can put the next project heading on the last line of a hit.
    for boundary in BREAK.finditer(quote):
        line = quote[boundary.end():].splitlines()[0]
        if _indent(line) <= indent or _heading(line.strip()):
            return boundary.start()
    return len(quote)


def build_contexts(resume: ResumeIntelligence, blocks: tuple[IndexedSource, ...]) -> dict:
    document = resume.document
    contexts = {}
    i = 0
    while i < len(blocks):
        first = blocks[i].evidence
        end = first.end_pos
        j = i + 1
        if BULLET.match(first.quote):
            indent = _indent(first.quote)
            end = first.start_pos + _bullet_end(first.quote, indent)
            while j < len(blocks) and end == blocks[j - 1].evidence.end_pos:
                candidate = blocks[j].evidence
                gap = document.text[end:candidate.start_pos]
                text = candidate.quote
                if (candidate.chunk_id != first.chunk_id or gap.strip()
                        or not 1 <= len(BREAK.findall(gap)) <= 2 or len(gap) > 32
                        or _indent(text) <= indent or BULLET.match(text)
                        or _heading(text.strip().splitlines()[0])
                        or document.text[first.start_pos:end].rstrip().endswith((".", "!", "?", ":"))):
                    break
                end = candidate.start_pos + _bullet_end(text, indent)
                j += 1
        span = SourceEvidence(
            document_id=first.document_id, chunk_id=first.chunk_id,
            start_pos=first.start_pos, end_pos=end, quote=document.text[first.start_pos:end],
        )
        document.validate_evidence(span)
        ids = [b.source_id for b in blocks[i:j]]
        for source_id in ids:
            contexts[source_id] = {"source_ids": ids, "evidence": span.model_dump()}
        i = j
    return contexts


def replay_retrieval(resume: ResumeIntelligence, report: dict) -> dict:
    """Check each original hit and reconstruct contexts. Never trust saved expansions."""
    blocks = resume_blocks(resume)
    lookup = {b.source_id: b for b in blocks}
    contexts = build_contexts(resume, blocks)
    digest = fingerprint(resume)
    if (report["resume_version"] != resume.resume_version
            or report["blocks_indexed"] != len(blocks)
            or report.get("resume_sha256", digest) != digest):
        raise ValueError("Retrieval and resume differ")
    mode = report.get("passages", "fragments")
    if mode not in {"fragments", "bullets"}:
        raise ValueError("Unknown passage mode")
    if mode == "bullets":
        lookup = {k: v for k, v in lookup.items() if contexts[k]["source_ids"][0] == k}
    if (report.get("passages_indexed", len(lookup)) != len(lookup)
            or type(report["top_k"]) is not int or report["top_k"] < 1):
        raise ValueError("Bad index metadata")
    queries = []
    seen = set()
    for row in report["queries"]:
        query = row["requirement"]
        if not query.strip() or query in seen:
            raise ValueError("Empty or duplicate query")
        seen.add(query)
        updated = {"requirement": query}
        for method in ("lexical", "vector", "hybrid"):
            if len(row[method]) > report["top_k"]:
                raise ValueError("Ranking exceeds its declared size")
            ranking = []
            ids = set()
            for hit in row[method]:
                block = lookup.get(hit["id"])
                if (not block or block.source_id in ids or block.section != hit["section"]
                        or any(hit[k] != v for k, v in block.evidence.model_dump().items())):
                    raise ValueError("Stale or duplicate retrieval hit")
                ids.add(block.source_id)
                ranking.append({**hit, "context": contexts[block.source_id]})
            updated[method] = ranking
        queries.append(updated)
    return {**report, "resume_sha256": digest, "queries": queries}
