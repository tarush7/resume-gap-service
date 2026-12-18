import pytest
from career_intelligence.document_processing import process_document
from career_intelligence.extraction_planner import PlannerConfig, plan_extraction, estimate_tokens


def doc(text, kind='job_description'):
    return process_document('test', kind, text)


def assert_lossless(document, batches, budget):
    slices = [s for b in batches for s in b.slices]
    assert ''.join(s.text for s in slices) == document.text
    for s in slices:
        assert document.text[s.start_pos:s.end_pos] == s.text
        assert any(c.chunk_id == s.chunk_id and c.start_pos <= s.start_pos < s.end_pos <= c.end_pos for c in document.chunks)
    assert all(b.estimated_source_tokens <= budget for b in batches)


def test_small():
    d = doc('Requirements\nPython and SQL.')
    b = plan_extraction(d)
    assert len(b) == 1
    assert b[0].tasks == ('skills','experience','requirements')
    assert_lossless(d,b,1400)


def test_unknown_and_company_preserved():
    d = doc('Unknown intro.\n\nAbout us\nCompany.\n\nBenefits\nTravel.')
    b = plan_extraction(d)
    assert_lossless(d,b,1400)


def test_resume():
    assert plan_extraction(doc('Skills\nPython', 'resume'))[0].tasks == ('skills','activities','facts')


def test_isolate_responsibilities():
    d = doc('Overview\n'+'Intro text. '*40+'\n\nResponsibilities\n'+'Create PRDs. '*40+'\n\nQualifications\n'+'Python. '*40)
    cfg = PlannerConfig(workload_cap=400)
    b = plan_extraction(d,cfg)
    assert any(all(s.section=='responsibilities' for s in x.slices) for x in b)
    assert_lossless(d,b,cfg.batch_budget)


def test_invalid_config():
    with pytest.raises(ValueError):
        plan_extraction(doc('Python'),PlannerConfig(context_tokens=100))


def test_deterministic():
    d = doc('Skills\nAPIs')
    assert plan_extraction(d) == plan_extraction(d)


def test_semchunk_split():
    pytest.importorskip('semchunk')
    d = doc('Responsibilities\r\n' + '- Build APIs and validate data.\r\n\r\n'*200)
    cfg=PlannerConfig(workload_cap=400)
    b=plan_extraction(d,cfg)
    assert len(b)>1
    assert_lossless(d,b,cfg.batch_budget)


def test_split_adapter():
    # Inject a deterministic stand-in to test offset translation independently.
    import re
    def split(text,size,counter):
        return [(m.start(),m.end()) for m in re.finditer(r'\S+',text)]
    d=doc('APIs  SQL\r\n'*100)
    cfg=PlannerConfig(workload_cap=200)
    b=plan_extraction(d,cfg,splitter=split)
    assert_lossless(d,b,cfg.batch_budget)


def test_split_rejects_missing_text():
    d=doc('APIs SQL '*200)
    with pytest.raises(ValueError,match='omitted'):
        plan_extraction(d,PlannerConfig(workload_cap=200),splitter=lambda *a: [(0,4)])
