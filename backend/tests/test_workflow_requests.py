import copy
import pytest
from app.access_backup import snapshot,validate
from app.migration import backup_snapshot
from test_access_api import access,auth,draft


def create(access,who='admin',key='request-create-0001',**changes):
    c,_,admin,worker,other,tokens=access
    if not hasattr(c,'request_site'):
        c.request_site=c.post('/api/v1/sites',json={'name':'synthetic workflow site'},headers=auth(tokens)).json()['site_id']
    body={'site_id':c.request_site,'title':'synthetic request','assignee_user_id':worker['user_id'],
          'due_at':2000000000,'instructions':'synthetic instructions',**changes}
    return c.post('/api/v1/assessment-requests',json=body,headers={**auth(tokens,who),'Idempotency-Key':key})


def transition(access,doc,operation,who='admin',key=None,**changes):
    return access[0].post('/api/v1/assessment-requests/'+doc['work_id']+'/transitions',
        json={'expected_version':doc['version'],'operation':operation,**changes},
        headers={**auth(access[-1],who),'Idempotency-Key':key or operation+'-'+str(doc['version'])+'-0001'})


def saved(access):
    c,_,_,_,_,tokens=access
    r=c.post('/api/v1/assessments',json={'site_id':c.request_site,'title':'synthetic saved',
        'document_state':'saved','tasks':[{'name':'synthetic task','risk_items':[{'hazard':'synthetic risk'}]}]},
        headers={**auth(tokens,'worker'),'Idempotency-Key':'workflow-document-0001'})
    assert r.status_code==201,r.text
    return r.json()


def test_assign_submit_changes_resubmit_approve_preserves_source_and_history(access):
    c,store,admin,worker,other,tokens=access
    original_clock=store.clock;store.clock=lambda:900
    r=create(access,measurement_group='verification');assert r.status_code==201,r.text
    requested=r.json();doc=saved(access);before=backup_snapshot(c.app.state.repository.db)['hashes']
    store.clock=lambda:1000
    r=transition(access,requested,'submit',who='worker',assessment_id=doc['assessment_id'],assessment_version=doc['version'])
    assert r.status_code==200,r.text
    submitted=r.json();assert submitted['state']=='submitted' and submitted['first_submitted_at']==1000
    store.clock=lambda:1100
    changed=transition(access,submitted,'request_changes',note='synthetic revision reason').json()
    assert changed['state']=='changes_requested' and changed['rework_count']==1
    resubmitted=transition(access,changed,'submit',who='worker',assessment_id=doc['assessment_id'],assessment_version=1).json()
    assert resubmitted['first_submitted_at']==1000 and resubmitted['submission_count']==2
    store.clock=lambda:1200
    r=transition(access,resubmitted,'approve');assert r.status_code==200,r.text
    approved=r.json();assert approved['state']=='approved' and approved['approved_at']==1200
    measured=c.get('/api/v1/admin/workflow/assessment-metrics',params={'measurement_group':'verification'},headers=auth(tokens)).json()
    assert [r['value'] for r in measured['results']]==[1,200,None]
    assert measured['measurement_group']=='verification' and measured['real_world_participation_verified'] is False
    prior=c.get('/api/v1/admin/workflow/assessment-metrics',params={'as_of':1050,'measurement_group':'verification'},headers=auth(tokens)).json()
    assert [r['value'] for r in prior['results']]==[0,None,None]
    assert c.get('/api/v1/admin/workflow/assessment-metrics',params={'measurement_group':'field'},headers=auth(tokens)).json()['submitted_assessment_count']==0
    # Expired sessions below the synthetic changed clock are not relevant; clock restored first.
    store.clock=original_clock
    history=c.get('/api/v1/assessment-requests/'+requested['work_id']+'/history',headers=auth(tokens)).json()
    assert [v['operation'] for v in history['items']]==['create','submit','request_changes','submit','approve']
    assert backup_snapshot(c.app.state.repository.db)['hashes']==before
    assert transition(access,approved,'request_changes',note='too late').status_code==409
    assert transition(access,approved,'reopen').status_code==422
    reopened=transition(access,approved,'reopen',note='synthetic new review').json()
    assert reopened['state']=='changes_requested' and reopened['approved_at'] is None
    assert reopened['rework_count']==2
    assert transition(access,reopened,'reopen',note='already open',key='reopen-invalid-0001').status_code==409
    assert validate(snapshot(store))['service_work_events']


def test_idempotency_optimistic_version_and_assignment_authorization(access):
    c,store,admin,worker,other,tokens=access
    r=create(access);doc=r.json()
    assert create(access).json()==doc
    assert create(access,title='changed').status_code==409
    assert create(access,who='worker').status_code==403
    assert c.get('/api/v1/assessment-requests/'+doc['work_id'],headers=auth(tokens,'other')).status_code==403
    assert c.get('/api/v1/assessment-requests',headers=auth(tokens,'other')).json()['items']==[]
    assert len(c.get('/api/v1/assessment-requests',headers=auth(tokens,'worker')).json()['items'])==1
    assert c.get('/api/v1/assessment-requests/'+doc['work_id']+'/request-form.txt',headers=auth(tokens,'worker')).status_code==200
    assert transition(access,doc,'submit',who='other',assessment_id='missing',assessment_version=1).status_code in (403,404)
    changed=transition(access,doc,'amend',due_at=2000000100,note='deadline changed').json()
    assert changed['due_at']==2000000100
    assert transition(access,doc,'cancel',note='old version').status_code==409
    cancelled=transition(access,changed,'cancel',note='cancel reason').json()
    assert cancelled['state']=='cancelled'
    assert create(access,key='request-create-extra').status_code==201
    assert len(validate(snapshot(store))['service_work_items'])==2


def test_self_approval_notes_and_revision_boundaries(access):
    c,_,admin,worker,other,tokens=access
    doc=create(access,assignee_user_id=admin['user_id']).json();source=saved(access)
    r=transition(access,doc,'submit',assessment_id=source['assessment_id'],assessment_version=1)
    assert r.status_code==200,r.text
    submitted=r.json()
    assert transition(access,submitted,'approve').status_code==403
    assert transition(access,submitted,'request_changes',who='worker',note='not admin').status_code==403
    assert transition(access,submitted,'approve',assessment_id=source['assessment_id'],assessment_version=1).status_code==422
    assert transition(access,submitted,'cancel',note='').status_code==422


def test_duplicate_assessment_assignment_and_new_identity_on_resubmit_are_rejected(access):
    c,_,admin,worker,other,tokens=access
    first=create(access).json();source=saved(access)
    submitted=transition(access,first,'submit',who='worker',assessment_id=source['assessment_id'],assessment_version=1).json()
    second=create(access,key='request-create-0002').json()
    assert transition(access,second,'submit',who='worker',assessment_id=source['assessment_id'],assessment_version=1).status_code==409
    changed=transition(access,submitted,'request_changes',note='reason').json()
    different=draft(c,tokens,'saved')
    assert transition(access,changed,'submit',who='worker',assessment_id=different['assessment_id'],assessment_version=1).status_code==422
    assert c.get('/api/v1/admin/workflow/assessment-metrics',headers=auth(tokens,'worker')).status_code==403


def test_deadlock_retry_is_bounded_and_revoked_actor_cannot_mutate(access,monkeypatch):
    import app.workflow_api as workflow
    from sqlalchemy import update
    from sqlalchemy.exc import OperationalError
    from app.access_store import users
    from app.errors import DomainError
    c,store,admin,worker,other,tokens=access
    with store.transaction() as conn:
        conn.execute(update(users).where(users.c.user_id==worker['user_id']).values(active=0))
    with pytest.raises(DomainError) as error:
        workflow.command(store,worker,'revoked-actor-0001','assessment_request',None,{},lambda *args:{})
    assert error.value.code=='FORBIDDEN'
    calls=[]
    def busy(*args):
        calls.append(1)
        raise OperationalError('synthetic',{},Exception(1213,'synthetic deadlock'))
    monkeypatch.setattr(workflow,'_command',busy)
    with pytest.raises(DomainError) as error:
        workflow.command(store,admin,'retry-actor-0001','assessment_request',None,{},lambda *args:{})
    assert error.value.code=='WORKFLOW_BUSY' and len(calls)==3
