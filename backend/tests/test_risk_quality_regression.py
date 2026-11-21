import copy
import json
import pytest
from fastapi.testclient import TestClient
from test_e5_candidates import bundle,provider
from app.candidate_conditions import has_asphyxiation_context
from app.models import GeneratedDraft
from app.main import create_app
from app.risk_candidate_api import RiskCandidateRequest,risk_candidates
from conftest import KEY

@pytest.mark.parametrize('query',[
    '수동 운반 대차 물품 운반', '산소 결핍이 없음', '밀폐 공간이 아닌 개방 창고',
    '질식 위험은 없음', '밀폐공간 아님',
])
def test_unprovided_or_explicitly_negative_context(query):
    assert not has_asphyxiation_context(query)

@pytest.mark.parametrize('query',[
    '밀폐 공간 내부로 대차를 밀어 운반', '산소 결핍 우려', '드라이아이스 보관',
    '환기 불량 창고', '밀폐공간은 없지만 유해가스 발생', '산소농도 측정 필요',
])
def test_real_asphyxiation_conditions_remain_supported(query):
    assert has_asphyxiation_context(query)

def test_guard_refills_in_order_keeps_sources_and_changes_no_raw_data(bundle,monkeypatch):
    repo,_,_=bundle;p=provider(bundle)
    import app.risk_candidate_api as api
    raw=api.retrieve(repo,p,'synthetic',20)
    # Simulate the production R-2253 metadata at the retrieval boundary.
    raw['items'][3]['metadata']['accident_type']='질식'
    before=copy.deepcopy(raw)
    monkeypatch.setattr(api,'retrieve',lambda *a:copy.deepcopy(raw))
    result=risk_candidates(repo,p,RiskCandidateRequest(query='수동 운반 대차 물품 운반'))
    assert [i['first_rank'] for i in result['items']]==[1,5,6,7,8]
    assert result['condition_guard']['asphyxiation_context_provided'] is False
    assert result['selection']['automatic_relevance_filter_applied'] is True
    assert result['diagnostics']['documents'][3]['disposition']=='work_condition_context_missing'
    assert raw==before
    allowed=risk_candidates(repo,p,RiskCandidateRequest(query='산소 결핍이 있는 밀폐공간으로 대차 운반'))
    assert allowed['items'][1]['metadata']['accident_type']=='질식'
    assert allowed['items'][1]['source_ids']==raw['items'][3]['source_ids']
    assert allowed['selection']['automatic_relevance_filter_applied'] is False

def test_duplicate_proposals_normalize_whitespace_without_merging_distinct_actions():
    data={'candidates':[
        {'hazard':'합성 위험1','citation_chunk_ids':['a'],'proposed_reduction_measures':[
            ' 체결 상태 확인 및 보호구 착용 ', '체결 상태 확인 및 보호구 착용',
            '체결  상태\n확인 및 보호구 착용', '체결 상태 확인 및 안전화 착용',
            '밸브 A 확인', '밸브 a 확인']},
        {'hazard':'합성 위험2','citation_chunk_ids':['b'],'proposed_reduction_measures':['체결 상태 확인 및 보호구 착용']}]}
    result=GeneratedDraft.model_validate(data)
    assert result.candidates[0].proposed_reduction_measures==[
        '체결 상태 확인 및 보호구 착용','체결 상태 확인 및 안전화 착용','밸브 A 확인','밸브 a 확인']
    assert result.candidates[1].proposed_reduction_measures==['체결 상태 확인 및 보호구 착용']
    assert result.candidates[0].citation_chunk_ids==['a']
    assert GeneratedDraft.model_validate_json(json.dumps(data)).model_dump()==result.model_dump()

def test_generation_persists_unique_proposals_and_replays_without_second_model_call(bundle):
    repo,_,_=bundle;p=provider(bundle)
    class DuplicateProvider:
        local_only=True;name='synthetic-duplicate-provider';calls=0
        async def generate(self,**kw):
            self.calls+=1
            return {'candidates':[{'hazard':'합성 위험','citation_chunk_ids':[kw['evidence'][0]['chunk_id']],
                'proposed_reduction_measures':['체결 상태 확인','체결 상태 확인','보호구 착용']}]}
    model=DuplicateProvider();app=create_app(database=repo.db,api_key=KEY,draft_provider=model)
    with TestClient(app,headers={'X-Project-Key':KEY}) as client:
        cid=p.search('x',1)[0]['chunk_id'];body={'work_text':'합성 작업','chunk_ids':[cid]}
        headers={'Idempotency-Key':'risk-quality-unique-0001'}
        r=client.post('/api/v1/drafts',json=body,headers=headers);assert r.status_code==200,r.text
        result=r.json();expected=['체결 상태 확인','보호구 착용']
        assert result['data']['candidates'][0]['proposed_reduction_measures']==expected
        stored=client.get('/api/v1/drafts/'+result['run_id']).json()
        assert stored['data']['candidates'][0]['proposed_reduction_measures']==expected
        assert client.post('/api/v1/drafts',json=body,headers=headers).json()==result
        assert model.calls==1
