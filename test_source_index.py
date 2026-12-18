import json
from dataclasses import replace

import pytest

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_planner import ExtractionBatch, SourceSlice, plan_extraction
from career_intelligence.source_index import build_source_index


def index(text, kind='job_description'):
    doc = process_document('test', kind, text)
    batch, = plan_extraction(doc)
    return doc, batch, build_source_index(doc, batch)


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
def test_offsets(newline):
    text = newline.join(['Requirements', '- Python and SQL.', '  Continued: café ₹.', '', '- APIs.'])
    doc, _, result = index(text)
    for block in result.blocks:
        evidence = block.evidence
        assert doc.text[evidence.start_pos:evidence.end_pos] == evidence.quote
        doc.validate_evidence(evidence)
    assert any('SQL.' + newline + '  Continued' in b.evidence.quote for b in result.blocks)


def test_bullets_and_paragraphs():
    _, _, result = index('Qualifications\n- Python\n- SQL\n\nA paragraph\nwith continuation.\n\n• APIs')
    assert [b.evidence.quote for b in result.blocks] == ['Qualifications', '- Python', '- SQL', 'A paragraph\nwith continuation.', '• APIs']


def test_render_and_resolve():
    doc, batch, result = index('Requirements\n- Python\n- SQL')
    payload = json.loads(result.render_source())
    assert result.batch_id == batch.batch_id
    assert set(payload) == {'S001','S002','S003'}
    for key, value in payload.items():
        assert result.resolve(key).quote == value['text']
        doc.validate_evidence(result.resolve(key))
    assert set(payload['S002']) == {'section', 'text'}


def test_unknown_id():
    _, _, result = index('Python')
    with pytest.raises(ValueError, match='Unknown source ID'):
        result.resolve('S999')


def test_stable_ids_and_repeated_text():
    doc, batch, result = index('Requirements\n- Python\n- Python')
    assert result == build_source_index(doc, batch)
    assert result.resolve('S002').quote == result.resolve('S003').quote
    assert result.resolve('S002').start_pos != result.resolve('S003').start_pos


def test_resume_and_unknown_content():
    _, _, result = index('Unrecognized introduction.\n\nSkills\nPython', 'resume')
    assert any(b.section == 'unclassified' for b in result.blocks)
    assert any(b.section == 'skills' for b in result.blocks)


def test_split_slice_absolute_offsets():
    doc = process_document('test','job_description','Alpha and Beta')
    c = doc.chunks[0]
    part = SourceSlice(c.chunk_id, c.section, 10, 14, 'Beta')
    batch = ExtractionBatch('test:batch:0002', (part,), ('skills',), 10)
    evidence = build_source_index(doc, batch).resolve('S001')
    assert (evidence.start_pos, evidence.end_pos, evidence.quote) == (10, 14, 'Beta')
    doc.validate_evidence(evidence)


@pytest.mark.parametrize('mutation', [{'text':'Fake'}, {'section':'invented'}, {'chunk_id':'unknown'}])
def test_invalid_slice(mutation):
    doc, batch, _ = index('Python')
    bad = replace(batch, slices=(replace(batch.slices[0], **mutation),))
    with pytest.raises(ValueError, match='Invalid or noncontiguous'):
        build_source_index(doc, bad)


def test_no_nonblank_blocks():
    doc, batch, _ = index('Python')
    with pytest.raises(ValueError, match='no nonblank'):
        build_source_index(doc, replace(batch, slices=()))
