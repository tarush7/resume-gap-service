import json
import sys

import pytest

from career_intelligence.contracts import ResumeIntelligence, SourceEvidence
from career_intelligence.document_processing import process_document
from career_intelligence.resume_retrieval import retrieve, main
from career_intelligence.retrieval_context import build_contexts, resume_blocks, replay_retrieval


def resume(text):
    return ResumeIntelligence(
        resume_version="v1", document=process_document("v1", "resume", text),
        skills=[], facts=[], activities=[], extraction_version="v1",
    )


def embed(texts):
    return [[1, int("flows" in text)] for text in texts]


@pytest.mark.parametrize("sep", ["\n\n", "\r\n\r\n", "\r\r", "\n  \n"])
def test_wrapped_bullet_both_directions(sep):
    bullet = sep.join(["   • Converted café workflows into", "      UX flows and", "      API specs."])
    r = resume("## Experience\n" + bullet + "\n Next Project\n • Led design.")
    result = retrieve(r, ["user flows", "user flows"], embed)
    row, = result["queries"]
    assert row["lexical"][0]["id"] == "S003"
    hits = {h["id"]: h for h in row["vector"]}
    assert hits["S004"]["quote"].endswith("Next Project")
    for key in ("S002", "S003", "S004"):
        c = hits[key]["context"]
        assert c["source_ids"] == ["S002", "S003", "S004"]
        assert c["evidence"]["quote"] == bullet
        r.document.validate_evidence(SourceEvidence(**c["evidence"]))
    assert hits["S005"]["context"]["source_ids"] == ["S005"]


@pytest.mark.parametrize("text", [
    "- Wrote\n\n- Other", "- Wrote\n\n   • Other", "- Wrote\n\n   1. Other",
    "- Wrote\n\nOther", "- Wrote\n\n   **Other**", "- Wrote.\n\n   Other",
    "- Wrote\n\n\n   Other", "- Wrote\n\n  ## Other", "Wrote\n\n   Other",
    "- Wrote\n\n  Skills\nPython",
])
def test_do_not_join(text):
    r = resume(text)
    c = build_contexts(r, resume_blocks(r))
    assert c["S001"]["source_ids"] == ["S001"]


def test_legacy_replay_offline(monkeypatch, capsys, tmp_path):
    r = resume("- Converted input to\n\n  UX flows.")
    result = retrieve(r, ["flows"], embed)
    old = json.loads(json.dumps(result))
    del old["resume_sha256"]
    for method in ("hybrid", "lexical", "vector"):
        for h in old["queries"][0][method]:
            h["context"] = {"evidence": "forged"}
    a, b = tmp_path / "resume", tmp_path / "report"
    a.write_text(r.model_dump_json())
    b.write_text(json.dumps(old))
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["retrieve", str(a), "--replay", str(b)])
    main()
    assert json.loads(capsys.readouterr().out) == result


@pytest.mark.parametrize("key", ["quote", "start_pos", "id", "section", "document_id", "chunk_id"])
def test_reject_stale_hit(key):
    r = resume("- Built reports.")
    result = retrieve(r, ["reports"], embed)
    result["queries"][0]["hybrid"][0][key] = "bad"
    with pytest.raises(ValueError):
        replay_retrieval(r, result)


def test_fingerprint_even_for_nonhits():
    r = resume("- UX flows.\n- Reports.")
    result = retrieve(r, ["flows"], embed, top_k=1)
    with pytest.raises(ValueError):
        replay_retrieval(resume("- UX flows.\n- Changed."), result)


def test_complete_bullets_are_embedded_once_and_keep_anchor():
    r = resume("- Created\n\n  UX flows.\n- Wrote SQL.")
    calls = []
    def record(texts):
        calls.append(texts)
        return embed(texts)
    report = retrieve(r, ["user flows"], record, passages="bullets")
    assert calls[0] == ["search_document: - Created\n\n  UX flows.", "search_document: - Wrote SQL."]
    assert report["blocks_indexed"] == 3 and report["passages_indexed"] == 2
    assert replay_retrieval(r, report) == report
    hit, = report["queries"][0]["lexical"]
    assert hit["id"] == "S001" and hit["quote"] == "- Created"
    assert hit["context"]["source_ids"] == ["S001","S002"]
    assert [h["id"] for h in report["queries"][0]["hybrid"]] == ["S001","S003"]


def test_replay_legacy_metadata_and_wrong_mode():
    r = resume("- Created\n\n  UX flows.")
    old = retrieve(r, ["flows"], embed)
    for key in ("resume_sha256", "passages", "passages_indexed"):
        del old[key]
    assert replay_retrieval(r, old)["queries"] == old["queries"]
    with pytest.raises(ValueError):
        replay_retrieval(r, {**old, "passages":"bullets"})
    with pytest.raises(ValueError):
        replay_retrieval(r, {**old, "top_k":0})
