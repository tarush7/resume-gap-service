"""Optional local, versioned vector reuse. Treat the cache as private data."""
import hashlib
import json
import logging
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable

import httpx


Embed = Callable[[list[str]], list[list[float]]]


def normalized(vectors, expected: int) -> list[tuple[float, ...]]:
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise ValueError("Embedding response count does not match the request")
    result = []
    for vector in vectors:
        if (not isinstance(vector, list) or not vector
                or any(type(x) not in (float, int) or not math.isfinite(x) for x in vector)):
            raise ValueError("Embedding response contains an invalid vector")
        norm = math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            raise ValueError("Invalid embedding norm")
        result.append(tuple(x / norm for x in vector))
    if len({len(v) for v in result}) > 1:
        raise ValueError("Inconsistent embedding dimensions")
    return result


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _load(path, key):
    try:
        record = json.loads(path.read_bytes())
        vector = record["vector"]
        if record["checksum"] == _hash([key, vector]):
            normalized([vector], 1)
            return vector
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    return None


def _store(path, key, vector):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump({"vector": vector, "checksum": _hash([key, vector])}, handle)
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


class CachedEmbedder:
    def __init__(self, embed: Embed, directory: Path, backend: str, model: str,
                 digest: str, *, refresh=False):
        if not digest:
            raise ValueError("Missing embedding model revision")
        self.namespace = _hash(["v1", backend.rstrip("/"), model, digest])
        self.embed, self.directory, self.refresh = embed, directory, refresh
        self.hits = self.misses = 0

    def __call__(self, texts):
        keys = {text: _hash([self.namespace, text]) for text in texts}
        values = {}
        for text, key in keys.items():
            vector = None if self.refresh else _load(self.directory / (key + ".json"), key)
            if vector is not None:
                values[text] = vector
        missing = [text for text in keys if text not in values]
        self.hits += len(values)
        self.misses += len(missing)
        if missing:
            fresh = self.embed(missing)
            normalized(fresh, len(missing))
            values.update(zip(missing, fresh))
            if len({len(v) for v in values.values()}) > 1:
                raise ValueError("Cached and fresh embedding dimensions differ")
            for text in missing:
                key = keys[text]
                try:
                    _store(self.directory / (key + ".json"), key, values[text])
                except OSError:
                    logging.getLogger(__name__).warning("Embedding cache write failed")
        return [values[text] for text in texts]


def ollama_embedder(client: httpx.Client, backend: str, model: str, directory=None, refresh=False):
    url = backend.rstrip("/")

    def embed(texts):
        vectors = []
        for start in range(0, len(texts), 32):
            inputs = texts[start:start + 32]
            response = client.post(url + "/api/embed",
                                   json={"model": model, "input": inputs, "truncate": False})
            response.raise_for_status()
            batch = response.json()["embeddings"]
            normalized(batch, len(inputs))
            vectors.extend(batch)
        return vectors

    if directory is None:
        return embed
    response = client.get(url + "/api/tags")
    response.raise_for_status()
    revisions = {m.get("digest") for m in response.json()["models"]
                 if model in (m.get("name"), m.get("model"))}
    if len(revisions) != 1:
        raise ValueError("Could not identify a unique local embedding model")
    return CachedEmbedder(embed, directory, backend, model, revisions.pop(), refresh=refresh)
