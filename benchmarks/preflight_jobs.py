"""Reproduce JD planning and evidence validation without sending any prompt."""
import argparse
from collections import Counter
import json
from pathlib import Path

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_planner import plan_extraction, PlannerConfig
from career_intelligence.extraction_transport import prepare_requests
from career_intelligence.source_index import build_source_index


def preflight(jobs):
    config = PlannerConfig()
    counts = Counter()
    peak = 0
    for job in jobs:
        doc = process_document(str(job["id"]), "job_description", job["job_description"])
        batches = plan_extraction(doc, config)
        if "".join(s.text for b in batches for s in b.slices) != doc.text:
            raise ValueError("Planner lost text")
        counts.update(documents=1, chunks=len(doc.chunks), batches=len(batches))
        for batch in batches:
            index = build_source_index(doc, batch)
            requests = prepare_requests(index, config)
            blocks = tuple(b for req in requests for b in req.index.blocks)
            if blocks != index.blocks:
                raise ValueError("Repacking changed source order or coverage")
            for req in requests:
                if (req.estimated_source_tokens > config.batch_budget or
                        req.estimated_input_tokens + config.output_reserve
                        + config.safety_reserve > config.context_tokens):
                    raise ValueError("Budget exceeded")
                peak = max(peak, req.estimated_input_tokens)
            for block in blocks:
                doc.validate_evidence(block.evidence)
            counts.update(blocks=len(blocks), requests=len(requests))
    if not jobs:
        raise ValueError("No jobs supplied")
    return dict(counts, distinct_texts=len({j["job_description"] for j in jobs}),
                peak_estimated_input=peak, ollama_calls=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    print(json.dumps(preflight(json.loads(parser.parse_args().jobs.read_bytes())["jobs"]), indent=2))
