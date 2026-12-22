"""Small labeled integration set. Mock mode is a plumbing check, never a model score."""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
import os
from pathlib import Path

import httpx
from pydantic import Field, model_validator
from typing import Literal

from career_intelligence.contracts import ResumeIntelligence
from career_intelligence.document_processing import process_document
from career_intelligence.embedding_cache import ollama_embedder
from career_intelligence.extraction_engine import make_ollama_sender
from career_intelligence.extraction_transport import StrictModel
from career_intelligence.resume_retrieval import MODEL, retrieve
from career_intelligence.semantic_review import review


class Case(StrictModel):
    job_id: str = Field(min_length=1)
    requirement: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    expected: Literal["demonstrated", "partial", "not_evidenced", "review", "unknown"]
    support: str | None = None
    kind: Literal["capability", "skill"] = "capability"

    @model_validator(mode="after")
    def validate_support(self):
        if self.expected in {"demonstrated", "partial"} and not (self.support or "").strip():
            raise ValueError("Missing supporting span")
        return self


def examples():
    text = ("## Experience\n- Converted feedback into\n\n  UX flows and specifications.\n"
            "- Reviewed PRDs written by the product owner.\n"
            "- Used SQL for daily reporting.\n"
            "- Never built the billing service.\n"
            "- Presented retention metrics to executives.\n"
            "- Shipped experiments with the engineering team.\n"
            "- Implemented idempotent ingestion for event streams.")
    r = ResumeIntelligence(document=process_document("sample", "resume", text),
                           resume_version="sample", skills=[], activities=[], facts=[],
                           extraction_version="fixture")
    rows = [
        ("product", "Create user flows", "demonstrated", "Converted feedback into\n\n  UX flows"),
        ("product", "Write PRDs", "partial", "Reviewed PRDs written by the product owner"),
        ("product", "Design wireframes", "not_evidenced", None),
        ("data", "Structured Query Language", "demonstrated", "Used SQL for daily reporting"),
        ("data", "Present retention metrics", "demonstrated", "Presented retention metrics"),
        ("data", "Administer Kubernetes", "not_evidenced", None),
        ("platform", "Build the billing service", "review", "Never built the billing service"),
        ("platform", "Prevent duplicate message processing", "demonstrated", "Implemented idempotent ingestion"),
        ("platform", "Passion for technology", "unknown", None),
    ]
    cases = [Case(job_id=j, requirement=n, quote="- " + n, expected=e, support=s,
                  kind="skill" if n == "Structured Query Language" else "capability")
             for j, n, e, s in rows]
    jobs = {j: "\n".join(c.quote for c in cases if c.job_id == j) for j, *_ in rows}
    return r, jobs, cases


def mock_vectors(texts):
    # Deterministic synthetic coordinates, including a paraphrase pair.
    groups = [("flows",), ("prd",), ("sql", "query language"), ("billing",),
              ("retention",), ("idempotent", "duplicate")]
    return [[1] + [int(any(w in text.lower() for w in group)) for group in groups]
            for text in texts]


def mock_reply(payload):
    body = json.loads(payload["messages"][1]["content"])
    decisions = []
    for item in body["items"]:
        # A scripted reply for the bundled examples only. No access to labels.
        n = item["requirement"]
        verdict = {"Write PRDs": "partial", "Build the billing service": "review",
                   "Passion for technology": "unknown", "Design wireframes": "not_evidenced",
                   "Administer Kubernetes": "not_evidenced"}.get(n, "demonstrated")
        ids = list(item["sources"])[:1] if verdict in {"partial", "demonstrated"} else []
        decisions.append(dict(id=item["id"], result=verdict, source_ids=ids,
                              explanation="Scripted example."))
    return dict(done=True, done_reason="stop", message={"content": json.dumps(dict(decisions=decisions))})


def _comparison(r, job_id, jd, cases):
    comparison = dict(resume_version=r.resume_version, job_id=job_id,
                      structurally_complete=True, skill_checks=[], capability_checks=[])
    for c in cases:
        if jd.count(c.quote) != 1:
            raise ValueError("A JD label needs one exact unambiguous source quote")
        start = jd.index(c.quote)
        group = dict(result="unknown", job_evidence=dict(quote=c.quote, document_id=job_id,
                     start_pos=start, end_pos=start+len(c.quote)))
        if c.kind == "skill":
            group["skills"] = [dict(name=c.requirement, result="unknown")]
        else:
            group["deliverable"] = c.requirement
        comparison[c.kind + "_checks"].append(group)
    return comparison


def evaluate(r, jobs, cases, embed, send, *, top_k=5, passages="fragments"):
    keys = [(c.job_id, c.requirement) for c in cases]
    if not cases or len(set(keys)) != len(keys):
        raise ValueError("Supply unique job and requirement labels")
    for c in cases:
        if c.support is not None and (not c.support.strip() or c.support not in r.document.text):
            raise ValueError("Support label absent from resume")
    groups = {j: [c for c in cases if c.job_id == j] for j in dict.fromkeys(c.job_id for c in cases)}
    comparisons = {j: _comparison(r, j, jobs[j], group) for j, group in groups.items()}
    ranking = retrieve(r, [c.requirement for c in cases], embed, top_k=top_k, passages=passages)
    by_name = {q["requirement"]: q for q in ranking["queries"]}
    methods = {}
    for method in ("lexical", "vector", "hybrid"):
        hits = [(by_name[c.requirement][method], c.support) for c in cases if c.support]
        ranks = [next((i for i, h in enumerate(row, 1) if s in h["context"]["evidence"]["quote"]), 0)
                 for row, s in hits]
        methods[method] = dict(labeled_spans=len(hits),
            raw_hits=sum(any(s in h["quote"] for h in row) for row, s in hits),
            context_hits=sum(bool(i) for i in ranks), top1=sum(i == 1 for i in ranks),
            reciprocal_rank_at_k=round(sum(1/i for i in ranks if i)/len(hits), 4) if hits else None)
    details = []
    calls = 0
    for j, group in groups.items():
        out = review(r, comparisons[j], jobs[j], ranking, send)
        calls += out["calls"]
        rows = {row["requirement"]: row for row in out["reviews"]}
        for c in group:
            row = rows[c.requirement]
            verdict = row["result"]
            supported = bool(c.support and any(
                c.support in row["sources"][key]["evidence"]["quote"]
                for key in row.get("cited_ids", [])))
            details.append(dict(job_id=j, requirement=c.requirement, expected=c.expected,
                result=verdict, status=row["status"], cited_support=supported,
                false_credit=verdict == "demonstrated" and (not supported or c.expected != verdict),
                matched=c.expected == verdict and (verdict not in ("demonstrated","partial") or supported)))
    return dict(passages=passages, jobs=len(groups), checks=len(details), top_k=top_k, retrieval=methods,
                hybrid_review_calls=calls, matched=sum(d["matched"] for d in details),
                false_credit=sum(d["false_credit"] for d in details),
                protocol_failures=sum(d["status"] not in ("accepted","deferred_duration") for d in details),
                outcomes=dict(Counter(d["result"] or d["status"] for d in details)), details=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-to-ollama", action="store_true")
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--jobs", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--passages", choices=["fragments","bullets"], default="fragments")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    live = args.send_to_ollama
    url = os.environ.get("OLLAMA_URL")
    if live and not url:
        parser.error("Set OLLAMA_URL")
    if args.resume or args.jobs or args.labels:
        if not (live and args.resume and args.jobs and args.labels):
            parser.error("Custom evaluation requires --resume, --jobs, --labels and --send-to-ollama")
        r = ResumeIntelligence.model_validate_json(args.resume.read_bytes())
        jobs = {str(j["id"]):j["job_description"] for j in json.loads(args.jobs.read_bytes())["jobs"]}
        cases = [Case.model_validate(c) for c in json.loads(args.labels.read_bytes())]
    else:
        r, jobs, cases = examples()
    with (httpx.Client(timeout=120) if live else nullcontext()) as client:
        result = evaluate(r, jobs, cases, ollama_embedder(client, url, MODEL) if live else mock_vectors,
                          make_ollama_sender(url) if live else mock_reply, top_k=args.top_k,
                          passages=args.passages)
    print(json.dumps(dict(mode="ollama" if live else "scripted_fixture",
                         dataset="custom" if args.labels else "synthetic", **result), indent=2))
    return int(bool(result["protocol_failures"] or result["false_credit"]))


if __name__ == "__main__":
    raise SystemExit(main())
