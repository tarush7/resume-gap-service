import pytest
from career_intelligence.contracts import SourceEvidence
from career_intelligence.document_processing import process_document


def check_lossless(doc):
    assert ''.join(c.text for c in doc.chunks) == doc.text
    assert doc.chunks[0].start_pos == 0
    assert doc.chunks[-1].end_pos == len(doc.text)
    for i, chunk in enumerate(doc.chunks):
        assert doc.text[chunk.start_pos:chunk.end_pos] == chunk.text
        if i:
            assert doc.chunks[i-1].end_pos == chunk.start_pos


@pytest.mark.parametrize('heading', ['## Key Responsibilities', '**Key Responsibilities**', 'Key Responsibilities:', 'Key Responsibilities\n--------------------', '**Key Responsibilities:**'])
def test_formats(heading):
    doc = process_document('j1', 'job_description', f'{heading}\n\n- Create PRDs\n\nQualifications\n- SQL\n')
    assert [c.section for c in doc.chunks] == ['responsibilities', 'qualifications']
    check_lossless(doc)


def test_adjacent_plain_headings():
    doc = process_document('j1', 'job_description', 'Key Responsibilities\nCreate PRDs\nQualifications\nSQL required')
    assert [c.section for c in doc.chunks] == ['responsibilities', 'qualifications']
    check_lossless(doc)


def test_bold_requirement_not_heading():
    text = '**4+ years of experience in product management**\n\n- APIs'
    doc = process_document('j1', 'job_description', text)
    assert len(doc.chunks) == 1 and doc.chunks[0].section == 'unclassified'
    check_lossless(doc)


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
def test_offsets_and_evidence(newline):
    text = newline.join(['  ', '**Responsibilities**', '', '- Create PRDs — café', '', 'Qualifications', '- SQL', ''])
    doc = process_document('j1', 'job_description', text)
    check_lossless(doc)
    assert [c.section for c in doc.chunks] == ['responsibilities', 'qualifications']
    quote = 'PRDs — café'
    start = text.index(quote)
    doc.validate_evidence(SourceEvidence(document_id='j1', chunk_id=doc.chunks[0].chunk_id, quote=quote, start_pos=start, end_pos=start+len(quote)))


def test_unknown_and_nested_content():
    text = 'Intro\n\n# Unfamiliar section\n\n- Qualifications\n\n```\nResponsibilities\n```\n\nBenefits\nPay and leave'
    doc = process_document('j1', 'job_description', text)
    assert [c.section for c in doc.chunks] == ['unclassified', 'unclassified', 'benefits']
    check_lossless(doc)


def test_resume():
    doc = process_document('r1', 'resume', 'Experience\n\nEngineer\n\nProjects\n\nAscend\n\nSkills\nPython')
    assert [c.section for c in doc.chunks] == ['employment', 'projects', 'skills']
    check_lossless(doc)


def test_no_headings():
    doc = process_document('j1', 'job_description', 'A plain document without recognizable headings.')
    assert len(doc.chunks) == 1
    check_lossless(doc)


def test_blank():
    with pytest.raises(ValueError):
        process_document('j1', 'job_description', ' \n')


def test_stable_ids():
    text = 'Overview\n\nRole details\n\nQualifications\nSQL'
    assert process_document('j1', 'job_description', text) == process_document('j1', 'job_description', text)


def test_sentence_style_headings():
    text = "In this role, you’ll make an impact in the following ways:\n\n- Create PRDs\n\nTo be successful in this role, we’re seeking the following:\n\n- SQL"
    doc = process_document('j1', 'job_description', text)
    assert [c.section for c in doc.chunks] == ['responsibilities', 'qualifications']
    check_lossless(doc)
