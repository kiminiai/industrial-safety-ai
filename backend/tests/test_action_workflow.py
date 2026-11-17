from app.access_backup import snapshot,validate,restore_empty
from app.access_store import AccessStore
from test_access_api import access,auth
from test_workflow_requests import create,saved,transition

def setup_action(access,due=1010):
    c,store,admin,worker,other,tokens=access
    original=store.clock;store.clock=lambda:1000
    request=create(access,measurement_group='verification').json();source=saved(access)
    submitted=transition(access,request,'submit','worker',assessment_id=source['assessment_id'],assessment_version=1).json()
    approved=transition(access,submitted,'approve').json()
    r=c.post('/api/v1/corrective-actions',json={'approved_request_id':approved['work_id'],
        'title':'synthetic action','instructions':'synthetic instruction','assignee_user_id':worker['user_id'],'due_at':due},
        headers={**auth(tokens),'Idempotency-Key':'action-create-0001'})
    assert r.status_code==201,r.text
    return r.json(),original

def change(access,d,operation,who='admin',**changes):
    return access[0].post('/api/v1/corrective-actions/'+d['work_id']+'/transitions',
        json={'expected_version':d['version'],'operation':operation,**changes},
        headers={**auth(access[-1],who),'Idempotency-Key':operation+'-'+str(d['version'])+'-0001'})

def metrics(access,**params):
    r=access[0].get('/api/v1/admin/workflow/action-metrics',params={'measurement_group':'verification',**params},headers=auth(access[-1]))
    assert r.status_code==200,r.text
    return {x['id']:x for x in r.json()['results']}

def test_overdue_display_human_check_report_confirmation_are_separate(access,tmp_path):
    c,store,admin,worker,other,tokens=access
    action,original=setup_action(access)
    assert change(access,action,'display_overdue').status_code==409
    store.clock=lambda:1020
    assert metrics(access)[12]['value']==100
    assert c.get('/api/v1/corrective-actions/'+action['work_id'],headers=auth(tokens)).json()['first_displayed_at'] is None
    assert change(access,action,'display_overdue','worker').status_code==403
    r=change(access,action,'display_overdue');assert r.status_code==200,r.text
    displayed=r.json();assert metrics(access)[13]['value'] is None
    assert metrics(access)[13]['detail']['first_display_mean_seconds']==10
    store.clock=lambda:1030
    checked=change(access,displayed,'check_overdue',note='human explicitly checked').json()
    assert metrics(access)[13]['value']==20
    assert metrics(access)[13]['detail']['first_human_check_mean_seconds']==20
    assert change(access,checked,'display_overdue').status_code==409
    assert change(access,checked,'report','worker',note='without evidence').status_code==422
    reported=change(access,checked,'report','worker',note='synthetic report',evidence_refs=['synthetic-evidence-1']).json()
    assert reported['state']=='reported' and reported['confirmed_at'] is None
    assert metrics(access)[12]['value']==100
    assert change(access,reported,'confirm','worker',note='self').status_code==403
    store.clock=lambda:1040
    confirmed=change(access,reported,'confirm',note='synthetic reviewer confirmation').json()
    assert confirmed['state']=='confirmed'
    m=metrics(access);assert m[12]['value']==0 and m[14]['value']==10
    assert metrics(access,as_of=1025)[12]['value']==100
    assert change(access,confirmed,'amend',due_at=1060,note='late change').status_code==409
    backup=snapshot(store);validate(backup)
    target=AccessStore('sqlite:///'+str(tmp_path/'roundtrip.sqlite'),test=True);target.initialize()
    try:
        restore_empty(target,backup)
        assert snapshot(target)['tables']['service_work_items']==backup['tables']['service_work_items']
        assert snapshot(target)['tables']['service_work_events']==backup['tables']['service_work_events']
    finally:target.engine.dispose();store.clock=original

def test_deadline_change_retains_history_but_resets_observation_episode(access):
    c,store,admin,worker,other,tokens=access;action,original=setup_action(access)
    store.clock=lambda:1020
    displayed=change(access,action,'display_overdue').json()
    revised=change(access,displayed,'amend',due_at=1100,note='synthetic extension').json()
    assert revised['first_displayed_at'] is None and metrics(access)[12]['value'] is None
    assert metrics(access,as_of=1015)[12]['value']==100
    history=c.get('/api/v1/corrective-actions/'+action['work_id']+'/history',headers=auth(tokens)).json()['items']
    assert history[-2]['snapshot']['first_displayed_at']==1020 and history[-2]['snapshot']['due_at']==1010
    assert history[-1]['snapshot']['due_at']==1100
    assert c.get('/api/v1/corrective-actions/'+action['work_id'],headers=auth(tokens,'other')).status_code==403
    assert c.get('/api/v1/corrective-actions',headers=auth(tokens,'other')).json()['items']==[]
    assert c.get('/api/v1/admin/workflow/action-metrics',headers=auth(tokens,'worker')).status_code==403
    store.clock=original

def test_unapproved_source_and_report_return_contract(access):
    c,store,admin,worker,other,tokens=access
    pending=create(access,key='unapproved-request-0001').json()
    body={'approved_request_id':pending['work_id'],'title':'synthetic','instructions':'synthetic',
        'assignee_user_id':worker['user_id'],'due_at':1000}
    assert c.post('/api/v1/corrective-actions',json=body,headers={**auth(tokens),'Idempotency-Key':'pending-action-0001'}).status_code==409
    action,original=setup_action(access)
    assert change(access,action,'confirm',note='no report').status_code==409
    reported=change(access,action,'report','worker',note='synthetic report',evidence_refs=['evidence-1']).json()
    returned=change(access,reported,'return',note='synthetic rework').json()
    assert returned['state']=='returned' and returned['reported_at'] is None
    assert change(access,returned,'confirm',note='not resubmitted').status_code==409
    store.clock=original
