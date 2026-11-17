"""Backend preview boundaries; synthetic references/model, no safety evaluation."""
import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import tables as t
from app.db import Database
from app.ingest import ingest
from app.main import create_app
from conftest import KEY


@pytest.fixture
def preview(tmp_path,source_bundle,monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED','1')
    db=Database.for_test(tmp_path/'preview.sqlite3');db.initialize();ingest(db,source_bundle)
    class Model:
        name='synthetic-preview-NOT-LLM';local_only=True;calls=0
        async def generate(self,*,work_text,evidence,schema):
            self.calls+=1
            return {'candidates':[
                {'hazard':'합성 접촉 위험','suggested_current_measures':'과거 조치',
                 'proposed_reduction_measures':['AI 제안 조치'],
                 'citation_chunk_ids':[x['chunk_id'] for x in evidence]},
                {'hazard':'합성 낙하 위험','citation_chunk_ids':[evidence[-1]['chunk_id']]}]}
    model=Model();app=create_app(database=db,api_key=KEY,draft_provider=model)
    with TestClient(app,headers={'X-Project-Key':KEY}) as client:
        site=client.post('/api/v1/sites',json={'name':'합성 현장'}).json()
        chunks=[x['chunk_id'] for x in client.get('/api/v1/hazards').json()['items']]
        run=client.post('/api/v1/drafts',json={'work_text':'실제 사용자가 입력한 합성 작업조건','chunk_ids':chunks},
            headers={'Idempotency-Key':'preview-run-0001'}).json()
        request={'site_id':site['site_id'],'title':'합성 평가표','task_name':'합성 작업',
                 'selected_candidate_indexes':[1,0]}
        yield client,db,model,run,request
    db.close()


def call(preview,request=None):
    client,db,model,run,data=preview
    return client.post(f"/api/v1/drafts/{run['run_id']}/assessment-preview",json=data if request is None else request)


@pytest.mark.parametrize('raw,title,conditions,expected',[
    ('물품 운반\n물품 운반\n대차로 상자를 옮깁니다.','물품 운반','','대차로 상자를 옮깁니다.'),
    ('물품 운반\n대차로 상자를 옮깁니다.\n통로가 좁습니다.','물품 운반','통로가 좁습니다.','대차로 상자를 옮깁니다.'),
    ('제목\r\n제목\r\n첫 작업\r\n첫 작업\r\n다음 작업','제목','','첫 작업\r\n첫 작업\r\n다음 작업'),
    ('첫 작업\n제목\n다음 작업','제목','','첫 작업\n제목\n다음 작업'),
    ('작업 중 통로가 좁습니다.','작업','통로가 좁습니다.','작업 중 통로가 좁습니다.'),
    ('제목','제목','','제목'),
    ('통로가 좁습니다.','다른 제목','통로가 좁습니다.','통로가 좁습니다.'),
])
def test_display_projection_only_removes_exact_boundary_fields(raw,title,conditions,expected):
    from app.assessment_preview import task_description
    assert task_description(raw,title,conditions)==expected


def test_duplicate_title_preview_preserves_original_run_and_does_not_call_model(preview):
    client,db,model,run,request=preview
    original='1. 물류창고 롤테이너 물류 이관\n1. 물류창고 롤테이너 물류 이관\n2. 롤테이너를 통해 택배상자 이동\n3. 장갑끼고 함.'
    with db.session(write=True) as c:
        c.execute(update(t.ai_runs).where(t.ai_runs.c.run_id==run['run_id']).values(work_text=original))
    result=call(preview,{**request,'task_name':'1. 물류창고 롤테이너 물류 이관'}).json()
    assert result['payload']['tasks'][0]['description']=='2. 롤테이너를 통해 택배상자 이동\n3. 장갑끼고 함.'
    assert client.get('/api/v1/drafts/'+run['run_id']).json()['work_text']==original
    assert model.calls==1 and result['model_called'] is False


def counts(db):
    with db.session() as c:
        return {table.name:c.execute(select(func.count()).select_from(table)).scalar() for table in t.metadata.tables.values()}


def test_preview_is_read_only_and_keeps_selection_order_and_all_evidence(preview):
    client,db,model,run,request=preview;before=counts(db)
    response=call(preview);assert response.status_code==200,response.text
    result=response.json();assert response.headers['Cache-Control']=='no-store'
    assert result['contract_version']=='assessment-preview-v1'
    assert result['assessment_created'] is result['model_called'] is result['safety_assessed'] is False
    assert [r['hazard'] for r in result['payload']['tasks'][0]['risk_items']]==['합성 낙하 위험','합성 접촉 위험']
    assert result['review']['items'][1]['citation_chunk_ids']==run['data']['candidates'][0]['citation_chunk_ids']
    assert len(result['review']['items'][1]['evidence'])==2
    assert model.calls==1 and counts(db)==before
    assert call(preview).json()==result and model.calls==1 and counts(db)==before


def test_reference_facts_stay_in_review_and_task_comes_from_stored_run(preview):
    result=call(preview).json();task=result['payload']['tasks'][0];risk=task['risk_items'][1]
    assert task['description']=='실제 사용자가 입력한 합성 작업조건' and task['conditions']==''
    assert result['payload']['document_state']=='draft'
    for field in ['current_measures','current_risk_level','expected_risk_level','assignee_name','assignee_department','due_date','completed_date','catalog_id']:
        assert risk[field] is None
    assert risk['measures']==[]
    assert result['review']['items'][1]['suggested_current_measures']=='과거 조치'
    assert result['review']['items'][1]['proposed_reduction_measures']==['AI 제안 조치']


@pytest.mark.parametrize('changes',[
    {'selected_candidate_indexes':[]},{'selected_candidate_indexes':[0,0]},
    {'selected_candidate_indexes':[-1]},{'selected_candidate_indexes':[True]},
    {'selected_candidate_indexes':['0']},{'selected_candidate_indexes':[2]},
    {'selected_candidate_indexes':[30]},{'work_text':'다른 작업으로 바꿔치기'},
    {'document_state':'saved'},{'completed_date':'2026-11-10'},
])
def test_invalid_selections_or_injected_state_rejected_without_writes(preview,changes):
    before=counts(preview[1]);request={**preview[4],**changes}
    assert call(preview,request).status_code==422
    assert counts(preview[1])==before and preview[2].calls==1


def test_unknown_site_and_run_and_missing_key(preview):
    client,db,model,run,request=preview
    assert call(preview,{**request,'site_id':'missing-site'}).json()['error']['code']=='SITE_NOT_FOUND'
    assert client.post('/api/v1/drafts/missing-run/assessment-preview',json=request).status_code==404
    assert client.post(f"/api/v1/drafts/{run['run_id']}/assessment-preview",json=request,headers={'X-Project-Key':'wrong'}).status_code==401


@pytest.mark.parametrize('status',['running','failed'])
def test_unfinished_run_is_not_previewable(preview,status):
    with preview[1].session(write=True) as c:
        c.execute(update(t.ai_runs).where(t.ai_runs.c.run_id==preview[3]['run_id']).values(status=status))
    response=call(preview)
    assert response.status_code==409 and response.json()['error']['code']=='DRAFT_NOT_READY'


def test_corrupted_stored_citations_are_not_silently_dropped(preview):
    output=copy.deepcopy(preview[3]['data']);output['candidates'][0]['citation_chunk_ids']=['foreign-source']
    with preview[1].session(write=True) as c:
        c.execute(update(t.ai_runs).where(t.ai_runs.c.run_id==preview[3]['run_id']).values(output_json=json.dumps(output)))
    response=call(preview)
    assert response.status_code==502 and response.json()['error']['code']=='INVALID_DRAFT_RECORD'
    assert 'foreign-source' not in response.text


def test_preview_checks_explicit_save_and_export_use_existing_contract(preview):
    client,db,model,run,request=preview
    result=call(preview).json();payload=result['payload']
    checks=client.post('/api/v1/assessment-checks',json=payload).json()
    assert checks['warning_count']>0 and checks['safety_assessed'] is False
    assert counts(db)['assessments']==0
    payload['tasks'][0]['risk_items'][0]['measures']=[{'text':'작성자가 검토 후 입력한 대책'}]
    payload['document_state']='saved'  # Explicit simulated user save; preview did not set this.
    saved=client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'preview-save-0001'})
    assert saved.status_code==201,saved.text
    data=saved.json();assert data['document_state']=='saved' and data['version']==1
    response=client.get(f"/api/v1/assessments/{data['assessment_id']}/export.xlsx",params={'expected_version':1})
    assert response.status_code==200 and response.content.startswith(b'PK\x03\x04')
    assert model.calls==1 and counts(db)['assessments']==1
