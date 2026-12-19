"""Reuse a complete JD extraction by replaying its Ollama replies."""

import hashlib
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .contracts import SourceDocument
from .extraction_engine import ExtractionRun, Sender, extract_job


logger = logging.getLogger(__name__)
EXTRACTION_MODULES = (
    "contracts", "degree_pathways", "document_processing", "extraction_engine",
    "extraction_planner", "extraction_transport", "response_protocol",
    "semantic_validation", "source_index",
)


def _fingerprint(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _cache_key(document: SourceDocument, backend: str) -> str:
    package = Path(__file__).parent
    versions = {
        name: hashlib.sha256((package / f"{name}.py").read_bytes()).hexdigest()
        for name in EXTRACTION_MODULES
    }
    return _fingerprint({
        "format": 1,
        "backend": backend,
        "extraction_modules": versions,
        "document_type": document.document_type,
        "text": document.text,
        "sections": [(c.section, c.start_pos, c.end_pos) for c in document.chunks],
    })


class _ReplayMismatch(Exception):
    """A saved reply does not match the request being replayed."""


def _replay(document: SourceDocument, saved: list) -> ExtractionRun:
    replies = iter(saved)

    def send(payload: dict) -> dict:
        reply = next(replies, None)
        if (not isinstance(reply, dict) or reply.get("request") != _fingerprint(payload)
                or not isinstance(reply.get("response"), dict)):
            raise _ReplayMismatch
        return reply["response"]

    run = extract_job(document, send)
    end = object()
    if not run.structurally_complete or next(replies, end) is not end:
        raise _ReplayMismatch
    return run


def _write(path: Path, replies: list[dict]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(replies, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class CacheMissError(Exception):
    """No verified complete JD extraction is available locally."""


def extract_job_cached(
    document: SourceDocument, send: Sender | None, *, cache_dir: Path, backend: str,
    refresh: bool = False,
) -> tuple[ExtractionRun, bool]:
    """Return the extraction and whether it used only cached replies."""
    path = cache_dir / f"{_cache_key(document, backend)}.json"
    if not refresh:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, list):
                return _replay(document, saved), True
        except (OSError, UnicodeError, json.JSONDecodeError, _ReplayMismatch):
            pass

    if send is None:
        raise CacheMissError("No complete matching cache entry")

    replies = []

    def record(payload: dict) -> dict:
        response = send(payload)
        replies.append({"request": _fingerprint(payload), "response": response})
        return response

    run = extract_job(document, record)
    if run.structurally_complete:
        try:
            _write(path, replies)
        except OSError as error:
            logger.warning("Could not save JD extraction cache: %s", error)
    return run, False
