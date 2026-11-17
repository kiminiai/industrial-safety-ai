import copy
from fastapi.testclient import TestClient
from app.main import create_app
from app.integrations import DisabledSearch
from app import tbm_schema
from test_access_api import access,auth
from test_workflow_requests import create,saved,transition
from conftest import KEY

def test_reported_delivery_requires_approved_matching_revision_and_preserves_corrections(access,monkeypatch):
    old,store,admin,worker,other,tokens=access
    request=create(access,measurement_group='verification').json();source=saved(access)
    submitted=transition(access,request,'submit','worker',assessment_id=source['assessment_id'],assessment_version=1).json()
    db=old.app.state.repository.db;tbm_schema.initialize(db)
    monkeypatch.setenv('TBM_PREPARATION_ENABLED','1')
    app=create_app(database=db,api_key=KEY,access_store=store,enforce_user_auth=True,search_provider=DisabledSearch())
    with TestClient(app,headers={'X-Project-Key':KEY,**auth(tokens)}) as c:
        prep_body={'site_id':source['site_id'],'title':'synthetic preparation','work_date':'2026-11-17',
            'work_text':'synthetic work','assessment_reference':{'assessment_id':source['assessment_id'],'version':1}}
        r=c.post('/api/v1/tbm/preparations',json=prep_body,headers={'Idempotency-Key':'delivery-prep-0001'});assert r.status_code==201,r.text
        prep=r.json()
        body={'approved_request_id':request['work_id'],'tbm_id':prep['tbm_id'],'tbm_version':1,
            'started_at':100,'ended_at':200,'participant_refs':['synthetic-attendee-1'],
            'education_content':'synthetic delivered content','action_notes':'synthetic followup',
            'evidence_refs':['synthetic-evidence-1']}
        def post(body,key='delivery-create-0001',who='worker'):
            return c.post('/api/v1/tbm-deliveries',json=body,headers={**auth(tokens,who),'Idempotency-Key':key})
        assert post(body).status_code==409
        approved=transition(access,submitted,'approve').json()
        r=post(body);assert r.status_code==201,r.text
        doc=r.json();assert doc['assessment_version']==1 and doc['measurement_group']=='verification'
        assert doc['legal_training_credit_verified'] is False and doc['participant_identity_verified'] is False
        assert post(body).json()==doc
        assert post(body,key='delivery-duplicate-0001').status_code==409
        assert post(body,key='delivery-other-0001',who='other').status_code==403
        path='/api/v1/tbm-deliveries/'+doc['work_id']
        assert c.get(path,headers=auth(tokens,'other')).status_code==403
        assert c.get('/api/v1/tbm-deliveries',headers=auth(tokens,'other')).json()['items']==[]
        corrected={k:v for k,v in body.items() if k not in ('approved_request_id','tbm_id','tbm_version')}
        corrected.update(expected_version=1,correction_reason='synthetic correction',participant_refs=['synthetic-attendee-1','synthetic-attendee-2'])
        r=c.post(path+'/corrections',json=corrected,headers={**auth(tokens,'worker'),'Idempotency-Key':'delivery-correct-0001'})
        assert r.status_code==200,r.text
        assert len(r.json()['participant_refs'])==2
        assert c.post(path+'/corrections',json=corrected,headers={**auth(tokens,'worker'),'Idempotency-Key':'delivery-stale-0001'}).status_code==409
        history=c.get(path+'/history').json()['items']
        assert len(history)==2 and history[0]['snapshot']['participant_refs']==['synthetic-attendee-1']
        assert c.get('/api/v1/tbm/preparations/'+prep['tbm_id']).json()==prep
        invalid=copy.deepcopy(body);invalid['participant_refs']*=2
        assert post(invalid,key='invalid-participants-0001').status_code==422
        future={**body,'started_at':4102444700,'ended_at':4102444800}
        assert post(future,key='future-delivery-0001').status_code==422
        no_ref={**prep_body,'assessment_reference':None}
        unrelated=c.post('/api/v1/tbm/preparations',json=no_ref,headers={'Idempotency-Key':'unrelated-prep-0001'}).json()
        assert post({**body,'tbm_id':unrelated['tbm_id']},key='unrelated-delivery-0001').status_code==422

def test_disabled_delivery_fails_before_claiming_execution(access):
    c,_,admin,worker,other,tokens=access
    r=c.post('/api/v1/tbm-deliveries',json={'approved_request_id':'not-real','tbm_id':'not-real','tbm_version':1,
        'started_at':100,'ended_at':200,'participant_refs':['synthetic'],'education_content':'synthetic',
        'action_notes':'synthetic','evidence_refs':['synthetic']},headers={**auth(tokens),'Idempotency-Key':'disabled-delivery-0001'})
    assert r.status_code==503
