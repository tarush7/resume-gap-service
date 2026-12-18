import json
from dataclasses import replace

import pytest
from pydantic import ValidationError

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_planner import plan_extraction, PlannerConfig, estimate_tokens
from career_intelligence.source_index import build_source_index, SourceIndex
from career_intelligence.extraction_transport import (
    GroupedExtractionResult, prepare_requests, render_compact_source,
)


def index():
    doc = process_document('test', 'job_description',
        '## Qualifications\n' + ''.join(f'- Skill {i}: ' + 'x'*50 + '\n' for i in range(12)))
    return build_source_index(doc, plan_extraction(doc)[0])


def test_compact_roundtrip():
    idx = index()
    data = json.loads(render_compact_source(idx))
    assert [(g['section'], k, v) for g in data for k,v in g['blocks'].items()] == [
        (b.section, b.source_id, b.evidence.quote) for b in idx.blocks]
    assert len(render_compact_source(idx)) < len(idx.render_source())


def test_keep_one_request_when_fits():
    idx = index()
    r, = prepare_requests(idx)
    assert r.index == idx
    assert r.estimated_source_tokens == estimate_tokens(r.source)
    assert r.messages()[1]['content'].endswith(r.source)


def test_repack_without_renumbering():
    idx = index()
    config = PlannerConfig(workload_cap=120)
    requests = prepare_requests(idx, config)
    assert len(requests) > 1
    assert tuple(b for r in requests for b in r.index.blocks) == idx.blocks
    assert len({r.request_id for r in requests}) == len(requests)
    for r in requests:
        assert r.estimated_source_tokens <= config.batch_budget
        assert r.estimated_input_tokens + config.output_reserve + config.safety_reserve <= config.context_tokens
        for b in r.index.blocks:
            assert r.index.resolve(b.source_id) == idx.resolve(b.source_id)


def test_indivisible_block_fails():
    with pytest.raises(ValueError, match='cannot fit'):
        prepare_requests(index(), PlannerConfig(workload_cap=10))


def test_prompt_overhead_fails():
    with pytest.raises(ValueError, match='cannot fit'):
        prepare_requests(index(), instructions='x'*30000)


def test_duplicate_ids_fail():
    idx = index()
    with pytest.raises(ValueError, match='duplicate'):
        prepare_requests(SourceIndex(idx.batch_id, idx.blocks + idx.blocks[:1]))


def test_grouped_transport_keeps_alternatives():
    r = GroupedExtractionResult.model_validate({'facts': [], 'experience': [
        {'source_id':'S001','scope':'domain','level':'required','duration':'3-5 years',
         'relation':'any_of','subjects':['Billing','RCM']}]})
    assert r.experience[0].subjects == ['Billing','RCM']
    assert r.experience[0].relation == 'any_of'


def test_transport_rejects_wrong_schema():
    with pytest.raises(ValidationError):
        GroupedExtractionResult.model_validate({'facts': [], 'experience': [], 'extra': 1})
