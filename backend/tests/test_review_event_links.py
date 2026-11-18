import time
import pytest
from sqlalchemy import select,func
from app.access_store import attempt_links
from test_access_api import access,auth,draft


def event(role,**updates):
    return dict(event_id='review-event-'+role,session_id='review-session-'+role,
        attempt_id='review-attempt-'+role,flow_id='service',flow_version='service-v3-verification',
        ui_version='synthetic-review-v1',step_id='saved_review',step_visit_id='review-visit-'+role,
        event_index=1,event_type='page_enter',page_id='assessment_saved_review',occurred_at=int(time.time()),
        elapsed_ms=0,active_ms=0,outcome='open',**updates)


@pytest.mark.parametrize('role',['admin','worker','developer'])
def test_own_review_event_links_exact_saved_revision_without_approval_claim(access,role):
    client,store,*_,tokens=access
    doc=draft(client,tokens,'saved');e=event(role)
    assert client.post('/api/v1/telemetry/events/batch',headers=auth(tokens,role),json={'events':[e]}).status_code==200
    body=dict(attempt_id=e['attempt_id'],assessment_id=doc['assessment_id'],assessment_version=1)
    r=client.post('/api/v1/telemetry/review-links',headers=auth(tokens,role),json=body)
    assert r.status_code==200,r.text
    assert not r.json()['duplicate'] and not r.json()['approval_verified']
    assert not r.json()['review_completed_verified'] and not r.json()['activity_measured']
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens,role),json=body).json()['duplicate']
    # Other roles cannot claim this attempt; no record can be replaced with a different document.
    other_role='worker' if role!='worker' else 'admin'
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens,other_role),json=body).status_code==409
    other=draft(client,tokens,'saved')
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens,role),json={**body,'assessment_id':other['assessment_id']}).status_code==409
    assert client.post('/api/v1/telemetry/attempt-links',headers=auth(tokens,role),json=body).status_code==409
    assert client.get('/api/v1/assessments/'+doc['assessment_id'],headers=auth(tokens,role)).json()==doc
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(attempt_links)).scalar()==1


@pytest.mark.parametrize('field,value',[('flow_id','assessment'),('step_id','task_input'),('page_id','assessment_input')])
def test_wrong_flow_step_or_page_is_not_a_review_link(access,field,value):
    client,store,*_,tokens=access;doc=draft(client,tokens,'saved');e=event('admin');e[field]=value
    assert client.post('/api/v1/telemetry/events/batch',headers=auth(tokens),json={'events':[e]}).status_code==200
    body=dict(attempt_id=e['attempt_id'],assessment_id=doc['assessment_id'],assessment_version=1)
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json=body).status_code==409
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(attempt_links)).scalar()==0


def test_review_link_does_not_switch_revisions_or_accept_drafts(access):
    from test_multi_risk_editing import edit_payload
    client,store,*_,tokens=access;doc=draft(client,tokens,'saved');e=event('admin')
    assert client.post('/api/v1/telemetry/events/batch',headers=auth(tokens),json={'events':[e]}).status_code==200
    body=dict(attempt_id=e['attempt_id'],assessment_id=doc['assessment_id'],assessment_version=1)
    assert client.post('/api/v1/telemetry/review-links',json=body).status_code==401
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json=body).status_code==200
    update=edit_payload(doc);update['title']='수정한 합성 문서'
    assert client.put('/api/v1/assessments/'+doc['assessment_id'],headers={**auth(tokens),'Idempotency-Key':'review-version-update'},json=update).status_code==200
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json={**body,'assessment_version':2}).status_code==409
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json={**body,'assessment_version':99999}).status_code==404
    unfinished=draft(client,tokens,'draft')
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json={**body,'assessment_id':unfinished['assessment_id']}).status_code==409
    assert client.post('/api/v1/telemetry/review-links',headers=auth(tokens),json={**body,'assessment_version':True}).status_code==422
    with store.engine.connect() as c:
        row=c.execute(select(attempt_links)).mappings().one()
    assert row['assessment_id']==doc['assessment_id'] and row['assessment_version']==1


def test_capabilities_describe_developer_reads_and_review_collection_context(access):
    data=access[0].get('/api/v1/capabilities').json()['kpi_measurement']
    assert data['administrator_only'] is False and data['developer_only'] is True
    assert data['review_link_url']=='/api/v1/telemetry/review-links'
    assert data['review_event_context']==dict(flow_id='service',step_id='saved_review',page_id='assessment_saved_review')
