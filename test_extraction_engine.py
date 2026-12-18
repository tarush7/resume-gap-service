import json
import httpx
import pytest

from career_intelligence.document_processing import process_document
from career_intelligence.extraction_engine import extract_job
from career_intelligence.extraction_planner import PlannerConfig


def document(kind='job_description'):
    return process_document('test', kind, '## Qualifications\n- Python\n- SQL\n- Docker\n')


def ok(payload, fenced=False, source_id=None):
    groups = json.loads(payload['messages'][1]['content'].split('\nSOURCE BLOCKS:\n', 1)[1])
    source_id = source_id or next(iter(groups[0]['blocks']))
    raw = json.dumps({'facts':[{'source_id':source_id,'kind':'skill','level':'required',
                               'relation':'unspecified','names':['Python']}], 'experience':[]})
    return {'done':True,'done_reason':'stop','message':{'content':f'```json\n{raw}\n```' if fenced else raw},
            'prompt_eval_count':100,'eval_count':30}


@pytest.mark.parametrize('fenced',[False,True])
def test_success(fenced):
    run = extract_job(document(), lambda p:ok(p,fenced))
    assert run.structurally_complete and len(run.attempts)==1
    assert run.attempts[0].status=='accepted'
    result = run.accepted[0]
    document().validate_evidence(result.resolve(result.result.facts[0].source_id))


def test_truncation_splits_without_renumbering():
    seen=[]
    def send(p):
        groups=json.loads(p['messages'][1]['content'].split('\nSOURCE BLOCKS:\n',1)[1])
        seen.append([k for g in groups for k in g['blocks']])
        return {'done_reason':'length'} if len(seen)==1 else ok(p)
    run=extract_job(document(),send)
    assert run.structurally_complete and len(run.attempts)==3
    assert seen[1]+seen[2]==seen[0]
    assert len({a.request_id for a in run.attempts})==3


def test_bounded_failure():
    run=extract_job(document(), lambda p:{'done_reason':'length'})
    assert len(run.attempts)==3 and not run.structurally_complete
    assert len(run.unresolved_request_ids)==2 and not run.accepted


def test_partial_recovery():
    calls=[]
    def send(p):
        calls.append(p)
        return ok(p) if len(calls)==2 else {'done_reason':'length'}
    run=extract_job(document(),send)
    assert not run.structurally_complete and len(run.accepted)==1
    assert len(run.unresolved_request_ids)==1


def test_invalid_reference():
    run=extract_job(document(),lambda p:ok(p,source_id='S999'))
    assert not run.structurally_complete and len(run.attempts)==1
    assert run.attempts[0].status=='invalid_reference'


@pytest.mark.parametrize('response',[{}, {'done':True,'done_reason':'stop','message':{'content':'{"facts":'}}])
def test_invalid_response(response):
    run=extract_job(document(),lambda p:response)
    assert not run.structurally_complete and run.attempts[0].status=='invalid_response'


def test_network_failure():
    def send(p): raise httpx.ReadTimeout('timed out')
    run=extract_job(document(),send)
    assert not run.structurally_complete and run.attempts[0].status=='transport_error'


def test_payload():
    def send(p):
        assert p['options']['num_predict']==3072
        assert p['options']['num_ctx']==8192
        assert p['think'] is False and p['format']['type']=='object'
        return ok(p)
    assert extract_job(document(),send).structurally_complete


def test_resume_rejected():
    with pytest.raises(ValueError,match='job descriptions only'):
        extract_job(document('resume'), lambda p:pytest.fail('No inference'))


def test_no_split_when_disabled():
    run=extract_job(document(),lambda p:{'done_reason':'length'},max_split_depth=0)
    assert len(run.attempts)==1 and not run.structurally_complete


def test_preflight_failure_no_calls():
    with pytest.raises(ValueError):
        extract_job(document(),lambda p:pytest.fail('No inference'),config=PlannerConfig(context_tokens=100))
