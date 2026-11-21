import asyncio,copy,json
import httpx,pytest
from app.providers import LocalChatProvider
from app.models import GeneratedDraft
from app.errors import DomainError
from app.candidate_conditions import chemical_operation,matches_chemical_operation
from app.risk_candidate_api import risk_candidates,RiskCandidateRequest
from test_e5_candidates import bundle,provider
from fastapi.testclient import TestClient
from app.main import create_app
from conftest import KEY

def test_truncated_batch_is_discarded_and_rebuilt_with_original_citations():
    seen=[]
    def handler(request):
        data=json.loads(request.content);refs=json.loads(data['messages'][1]['content'])['reference_passages'];seen.append(refs)
        if len(refs)>2:
            return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'partial'}}]})
        result={'candidates':[{'hazard':'합성 위험 '+r['chunk_id'],'suggested_current_measures':None,
            'proposed_reduction_measures':['합성 제안'],'citation_chunk_ids':[r['chunk_id']]}for r in refs]}
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}]})
    p=LocalChatProvider(base_url='http://127.0.0.1:8001/v1',model='synthetic',egress_reviewed=True,transport=httpx.MockTransport(handler))
    evidence=[{'chunk_id':str(i),'text':'합성 자료'}for i in range(5)]
    raw=asyncio.run(p.generate(work_text='합성 작업',evidence=evidence,schema=GeneratedDraft.model_json_schema()))
    result=GeneratedDraft.model_validate_json(raw)
    assert [c.citation_chunk_ids for c in result.candidates]==[[str(i)]for i in range(5)]
    assert [len(x)for x in seen]==[5,2,3,1,2]

def test_single_truncation_never_becomes_success_or_loops():
    calls=[]
    def handler(request):
        calls.append(1)
        return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'{}'}}]})
    p=LocalChatProvider(base_url='http://127.0.0.1:8001/v1',model='synthetic',egress_reviewed=True,transport=httpx.MockTransport(handler))
    with pytest.raises(DomainError)as exc:
        asyncio.run(p.generate(work_text='합성',evidence=[{'chunk_id':'a','text':'합성'}],schema=GeneratedDraft.model_json_schema()))
    assert exc.value.code=='MODEL_OUTPUT_TRUNCATED' and len(calls)==1

@pytest.mark.parametrize('query,expected',[
    ('세정제를 계량해 물에 희석합니다','희석'),('세정제 소분 작업','소분|분주'),
    ('사다리 물품 정리',None),('세정제 희석하지 않고 옮깁니다',None),
    ('세정제로 바닥 청소',None)])
def test_specific_process_only(query,expected):assert chemical_operation(query)==expected

def test_repeated_hazard_sentence_does_not_establish_task_alignment():
    doc={'metadata':{'work_step':'일반 창고 / 재고 정리 (선반)','risk_factor':'세정제 희석 시 피부 접촉'}}
    assert not matches_chemical_operation(doc,'희석')
    doc['metadata']['work_step']='세정제 희석 / 계량 및 용기 옮김'
    assert matches_chemical_operation(doc,'희석')

def test_guard_keeps_matching_task_only_without_mutating_records(bundle,monkeypatch):
    repo,_,_=bundle;p=provider(bundle)
    import app.risk_candidate_api as api
    raw=api.retrieve(repo,p,'synthetic',20)
    for doc in raw['items']:doc['metadata']['work_step']='선반 정리'
    raw['items'][4]['metadata']['work_step']='세정제 희석 작업'
    original=copy.deepcopy(raw)
    monkeypatch.setattr(api,'retrieve',lambda *a:copy.deepcopy(raw))
    result=risk_candidates(repo,p,RiskCandidateRequest(query='세정제를 물에 희석'))
    assert len(result['items'])==1 and result['items'][0]['first_rank']==5
    assert result['condition_guard']['work_mismatch_withheld_count']==6
    assert any(d['disposition']=='work_context_mismatch'for d in result['diagnostics']['documents'])
    assert raw==original
    for doc in raw['items']:doc['metadata']['work_step']='선반 정리'
    result=risk_candidates(repo,p,RiskCandidateRequest(query='세정제 희석'))
    assert result['items']==[] and result['state']=='no_results'
    assert result['no_results_reason']=='work_conditions_need_clarification'

def test_stale_mismatched_selection_is_blocked_before_model_call(bundle):
    repo,_,_=bundle;p=provider(bundle)
    class NeverCalled:
        local_only=True;name='synthetic'
        async def generate(self,**kw):raise AssertionError('Mismatched context reached model')
    app=create_app(database=repo.db,api_key=KEY,draft_provider=NeverCalled())
    with TestClient(app,headers={'X-Project-Key':KEY})as client:
        cid=p.search('x',1)[0]['chunk_id']
        reply=client.post('/api/v1/drafts',json={'work_text':'세정제 희석','chunk_ids':[cid]})
        assert reply.status_code==422 and reply.json()['error']['code']=='WORK_CONTEXT_MISMATCH'
