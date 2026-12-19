"""Inspect lexical, vector and hybrid retrieval against a versioned résumé."""

import argparse
import json
import os
from pathlib import Path
import re

import httpx

from .contracts import ResumeIntelligence
from .embedding_cache import CachedEmbedder, Embed, normalized, ollama_embedder
from .retrieval_context import build_contexts, fingerprint, replay_retrieval, resume_blocks
from .source_index import IndexedSource


MODEL = "nomic-embed-text:v1.5"
TERMS = re.compile(r"[^\W_]+(?:[+#]+)?", re.UNICODE)
STOP_WORDS = {"a", "an", "and", "for", "in", "of", "or", "the", "to", "with"}


def _terms(text: str) -> set[str]:
    text = text.casefold()
    for pattern, replacement in (
        (r"\bux flows?\b", "user flows"),
        (r"\bproduct requirements documents?\b", "prd"),
        (r"\bprds\b", "prd"),
        (r"\bstructured query language\b", "sql"),
        (r"\bpostgres\b", "postgresql"),
    ):
        text = re.sub(pattern, replacement, text)
    return set(TERMS.findall(text)) - STOP_WORDS


def _embeddings(embed: Embed, texts: list[str]) -> list[tuple[float, ...]]:
    return normalized(embed(texts), len(texts))


def _format_hit(block: IndexedSource, lexical: int, similarity: float) -> dict:
    return {
        "id": block.source_id,
        "section": block.section,
        **block.evidence.model_dump(),
        "lexical_overlap": lexical,
        "cosine_similarity": round(similarity, 5),
    }


def retrieve(
    resume: ResumeIntelligence, queries: list[str], embed: Embed, *, top_k: int = 5,
    passages: str = 'fragments',
) -> dict:
    """Index source blocks once and search every supplied requirement."""
    if not queries or any(not query.strip() for query in queries) or top_k < 1:
        raise ValueError("Supply nonblank requirements and a positive top-k")
    blocks = resume_blocks(resume)
    contexts = build_contexts(resume, blocks)
    raw_count = len(blocks)
    if passages == "bullets":
        # Keep the anchor ID and original snippet. Rank each expanded span once.
        blocks = tuple(b for b in blocks if contexts[b.source_id]["source_ids"][0] == b.source_id)
        texts = [contexts[b.source_id]["evidence"]["quote"] for b in blocks]
    elif passages == "fragments":
        texts = [b.evidence.quote for b in blocks]
    else:
        raise ValueError("Choose fragments or bullets")
    passage_vectors = _embeddings(embed, [f"search_document: {text}" for text in texts])
    queries = list(dict.fromkeys(query.strip() for query in queries))
    query_vectors = _embeddings(embed, [f"search_query: {query}" for query in queries])
    if len({len(v) for v in passage_vectors + query_vectors}) != 1:
        raise ValueError("Passage and query embedding dimensions differ")
    passage_terms = [_terms(text) for text in texts]
    results = []
    for query, query_vector in zip(queries, query_vectors):
        terms = _terms(query)
        overlaps = [len(terms & words) for words in passage_terms]
        similarities = [sum(a * b for a, b in zip(query_vector, vector))
                        for vector in passage_vectors]
        lexical = sorted((i for i, count in enumerate(overlaps) if count),
                         key=lambda i: (-overlaps[i], i))
        vector = sorted(range(len(blocks)), key=lambda i: (-similarities[i], i))
        fusion: dict[int, float] = {}
        for ranking in (lexical[:top_k], vector[:top_k]):
            for rank, index in enumerate(ranking, start=1):
                fusion[index] = fusion.get(index, 0.0) + 1 / (60 + rank)
        hybrid = sorted(fusion, key=lambda i: (-fusion[i], -similarities[i], i))

        def hits(ranking: list[int]) -> list[dict]:
            return [{**_format_hit(blocks[i], overlaps[i], similarities[i]),
                     'context': contexts[blocks[i].source_id]}
                    for i in ranking[:top_k]]

        results.append({"requirement": query, "lexical": hits(lexical),
                        "vector": hits(vector), "hybrid": hits(hybrid)})
    return {"resume_version": resume.resume_version, "resume_sha256": fingerprint(resume),
            "blocks_indexed": raw_count, "passages": passages, "passages_indexed": len(blocks),
            "top_k": top_k, "queries": results}


def _comparison_queries(path: Path) -> list[str]:
    report = json.loads(path.read_text(encoding="utf-8"))
    return [item["deliverable"] for item in report.get("capability_checks", [])] + [
        skill["name"] for group in report.get("skill_checks", []) for skill in group["skills"]
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resume", type=Path, help="Extracted ResumeIntelligence JSON")
    parser.add_argument("--query", action="append", default=[], help="Repeat per JD requirement")
    parser.add_argument("--comparison", type=Path, action="append", default=[],
                        help="Add requirements from an existing comparison report")
    parser.add_argument("--passages", choices=["fragments", "bullets"])
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--replay", type=Path, help="Rebuild contexts from saved rankings offline")
    parser.add_argument("--embedding-cache-dir", type=Path, help="Private directory for reusable vectors")
    parser.add_argument("--refresh-embeddings", action="store_true")
    args = parser.parse_args()
    if args.refresh_embeddings and not args.embedding_cache_dir:
        parser.error("Refresh requires --embedding-cache-dir")
    if args.replay:
        if args.query or args.comparison or args.embedding_cache_dir or args.passages:
            parser.error("Replay uses only the saved queries")
        try:
            resume = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
            report = replay_retrieval(resume, json.loads(args.replay.read_bytes()))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            parser.error(f"Cannot verify saved retrieval ({type(error).__name__})")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    base_url = os.environ.get("OLLAMA_URL")
    if not base_url:
        parser.error("Set OLLAMA_URL to the Ollama server with the embedding model installed")
    try:
        resume = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
        queries = args.query + [query for path in args.comparison
                                for query in _comparison_queries(path)]
        with httpx.Client(timeout=120) as client:
            embed = ollama_embedder(client, base_url, MODEL, args.embedding_cache_dir,
                                    args.refresh_embeddings)
            report = retrieve(resume, queries, embed, top_k=args.top_k,
                              passages=args.passages or 'fragments')
            if isinstance(embed, CachedEmbedder):
                report["embedding_cache"] = {"hits": embed.hits, "misses": embed.misses}
    except httpx.HTTPStatusError as error:
        parser.error(f"Ollama embedding request returned HTTP {error.response.status_code}. "
                     f"Check whether {MODEL} is installed and each input fits its context.")
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Retrieval failed ({type(error).__name__}). Check inputs and embedding model.")
    print(json.dumps({"embedding_model": MODEL, **report}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
