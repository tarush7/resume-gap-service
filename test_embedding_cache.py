import json
import httpx
import pytest

from career_intelligence.embedding_cache import CachedEmbedder, ollama_embedder
from career_intelligence.resume_retrieval import retrieve
from test_retrieval_context import resume, embed


def test_reuse_order_namespaces_and_privacy(tmp_path):
    calls = []
    def generate(texts):
        calls.append(texts)
        return embed(texts)
    def cache(model="v1", digest="d", host="private", refresh=False):
        return CachedEmbedder(generate, tmp_path, host, model, digest, refresh=refresh)
    r = resume("- Created UX flows.\n- confidential")
    cold = cache()
    expected = retrieve(r, ["flows", "flows"], cold)
    assert cold.misses == 3
    warm = cache()
    assert retrieve(r, ["flows"], warm) == expected
    assert warm.hits == 3 and len(calls) == 2
    retrieve(r, ["flows", "SQL"], warm)
    assert calls[-1] == ["search_query: SQL"]
    for obj in (cache(model="v2"), cache(digest="next"), cache(host="elsewhere"), cache(refresh=True)):
        obj(["search_query: SQL"])
        assert obj.misses == 1
    for p in tmp_path.iterdir():
        assert p.stat().st_mode & 0o077 == 0
        assert all(x not in p.read_text() for x in ("confidential", "private", "SQL"))


@pytest.mark.parametrize("bad", [[], [[0]], [[float("nan")]], [[float("inf")]], [[True]], ["v"]])
def test_never_save_bad(tmp_path, bad):
    with pytest.raises(ValueError):
        CachedEmbedder(lambda _: bad, tmp_path, "url","m","v")(["x"])
    assert not list(tmp_path.iterdir())


def test_corruption_order_duplicate_and_refresh(tmp_path):
    c = CachedEmbedder(embed, tmp_path, "url", "m", "d")
    assert c(["A", "A"]) == [[1, 0], [1, 0]]
    file, = tmp_path.iterdir()
    for bad in ("{", '{"vector":[4],"checksum":"bad"}'):
        file.write_text(bad)
        assert c(["A"]) == [[1, 0]]
    assert c.misses == 3
    assert c(["flows", "A", "flows"]) == [[1, 1], [1, 0], [1, 1]]


def test_transport_batch_limit_and_digest_change(tmp_path):
    calls = []
    digest = "current"
    def handle(req):
        if req.method == "GET":
            assert req.url.path == "/api/tags"
            return httpx.Response(200,json={"models":[{"name":"m","digest":digest}]})
        data = json.loads(req.content)
        assert data["truncate"] is False
        calls.append(len(data["input"]))
        return httpx.Response(200, json={"embeddings":embed(data["input"])})
    with httpx.Client(transport=httpx.MockTransport(handle)) as c:
        for digest in ("current", "current", "updated"):
            fn = ollama_embedder(c, "http://test", "m", tmp_path)
            assert len(fn(list(map(str, range(33))))) == 33
    assert calls == [32, 1, 32, 1]
