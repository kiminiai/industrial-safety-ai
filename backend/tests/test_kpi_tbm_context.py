import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.integrations import DisabledSearch
from app import tbm_schema
from app.kpi_tbm_context import context
from test_access_api import access,auth,draft
from conftest import KEY


def test_context_is_not_approval_execution_time_or_attempt_evidence():
    doc={'tbm_id':'tbm-1','version':1,'input':{'assessment_reference':None},'education':None,'references':[]}
    r=context(doc)
    assert r['assessment_reference'] is None
    assert r['preparation_activity_seconds'] is None and r['kpi11_approved_reuse_percent'] is None
    assert not r['approval_verified'] and not r['training_performed_verified'] and not r['attempt_linkage_verified']


def test_disabled_and_worker_are_rejected(access):
    c,_,*_,tokens=access
    path='/api/v1/admin/kpi/tbm/missing/revisions/1/context'
    assert c.get(path,headers=auth(tokens,'worker')).status_code==403
    assert c.get(path,headers=auth(tokens)).status_code==503


def test_actual_immutable_revision_and_no_source_text_disclosure(access,monkeypatch):
    old,store,*_,tokens=access
    monkeypatch.setenv('TBM_PREPARATION_ENABLED','1')
    db=old.app.state.repository.db;tbm_schema.initialize(db)
    saved=draft(old,tokens,'saved')
    app=create_app(database=db,api_key=KEY,access_store=store,enforce_user_auth=True,search_provider=DisabledSearch())
    with TestClient(app,headers={'X-Project-Key':KEY,**auth(tokens)}) as c:
        body={'site_id':saved['site_id'],'title':'synthetic private title','work_date':'2026-11-17',
              'work_text':'synthetic private work text','reference_chunk_ids':[],
              'assessment_reference':{'assessment_id':saved['assessment_id'],'version':saved['version']}}
        r=c.post('/api/v1/tbm/preparations',json=body,headers={'Idempotency-Key':'context-create-0001'})
        assert r.status_code==201,r.text
        doc=r.json();path=f"/api/v1/admin/kpi/tbm/{doc['tbm_id']}/revisions/1/context"
        r=c.get(path);assert r.status_code==200,r.text
        assert r.json()['tbm_version']==1 and r.json()['assessment_reference']==body['assessment_reference']
        assert r.json()['approval_verified'] is False and r.json()['education_prepared'] is False
        assert 'private title' not in r.text and 'private work text' not in r.text
        r=c.put(f"/api/v1/tbm/preparations/{doc['tbm_id']}",json={**body,'title':'changed','expected_version':1},
                headers={'Idempotency-Key':'context-update-0001'})
        assert r.status_code==200,r.text
        assert c.get(path).json()['tbm_version']==1
        assert c.get(path.replace('/1/context','/2/context')).json()['tbm_version']==2
        assert c.get(path.replace('/1/context','/999/context')).status_code==404
        assert c.get(path,headers=auth(tokens,'worker')).status_code==403


# Measurement administration is now developer-only; normal actor collection remains unchanged.
from test_access_api import auth as _role_auth
def auth(tokens,name="developer"):
    return _role_auth(tokens,name)
