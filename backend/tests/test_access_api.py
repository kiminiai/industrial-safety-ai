import json
import secrets
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,update
from app.access_store import AccessStore,users,sessions,notifications
from app.db import Database
from app.main import create_app
from app.ingest import ingest
from conftest import KEY

PASSWORD='synthetic-test-password-only'


@pytest.fixture
def access(tmp_path,source_bundle,monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED','1')
    store=AccessStore('sqlite:///'+str(tmp_path/'access.sqlite'),test=True);store.initialize()
    admin=store.create_user('admin',PASSWORD,'합성 관리자','admin')
    worker=store.create_user('worker',PASSWORD,'합성 실무자','worker')
    other=store.create_user('other',PASSWORD,'다른 합성 실무자','worker')
    store.create_user('developer',PASSWORD,'합성 개발자','developer')
    db=Database.for_test(tmp_path/'business.sqlite')
    app=create_app(database=db,api_key=KEY,access_store=store,enforce_user_auth=True)
    with TestClient(app,headers={'X-Project-Key':KEY}) as client:
        ingest(db,source_bundle)
        tokens={name:client.post('/api/v1/auth/login',json={'username':name,'password':PASSWORD}).json()['access_token']
                for name in ('admin','worker','other','developer')}
        yield client,store,admin,worker,other,tokens
    store.engine.dispose();db.close()


def auth(tokens,name='admin'):return {'Authorization':'Bearer '+tokens[name]}


def draft(client,tokens,state='draft'):
    headers={**auth(tokens),'Idempotency-Key':'test-'+secrets.token_hex(10)}
    site=client.post('/api/v1/sites',json={'name':'권한 합성 현장'},headers=headers).json()
    response=client.post('/api/v1/assessments',headers=headers,json={'site_id':site['site_id'],'title':'합성 미완료 평가표',
        'document_state':state,'tasks':[{'name':'합성 작업','description':'기능 시험','risk_items':[{'hazard':'합성 위험'}]}]})
    assert response.status_code==201,response.text
    return response.json()


def send(access,document,key='reminder-test-0001',who='admin',recipients=None):
    client,store,admin,worker,other,tokens=access
    return client.post('/api/v1/notifications/reminders',headers={**auth(tokens,who),'Idempotency-Key':key},
        json={'assessment_id':document['assessment_id'],'expected_version':document['version'],
              'recipient_ids':recipients or [worker['user_id']]})


def test_workspace_overview_counts_are_role_protected_and_not_safety_verdicts(access):
    client,store,admin,worker,other,tokens=access
    draft(client,tokens);draft(client,tokens,'saved')
    assert client.get('/api/v1/workspace').status_code==401
    entry=client.get('/api/v1/workspace',headers=auth(tokens,'worker'))
    assert entry.headers['cache-control']=='no-store'
    assert entry.json()['administrator']=={'available':False,'overview_url':None}
    assert client.get('/api/v1/admin/overview',headers=auth(tokens,'worker')).status_code==403
    overview=client.get('/api/v1/admin/overview',headers=auth(tokens)).json()
    assert overview['assessment_counts']=={'draft':1,'saved':1}
    assert overview['active_worker_count']==2
    recipients=client.get('/api/v1/admin/users?limit=1',headers=auth(tokens)).json()
    assert recipients['total']==2 and len(recipients['items'])==1
    assert overview['state_meaning']=='document_state_only_not_safety_or_approval'
    page=client.get('/api/v1/admin/assessments/incomplete?limit=1&offset=1',headers=auth(tokens)).json()
    assert page['items']==[] and page['total']==1


def test_notification_paging_read_and_sse_browser_reconnect_cursor(access):
    client,store,admin,worker,other,tokens=access
    document=draft(client,tokens)
    assert send(access,document).status_code==201
    inbox=client.get('/api/v1/notifications?limit=1',headers=auth(tokens,'worker')).json()
    assert inbox['total']==inbox['unread_count']==1
    row=inbox['items'][0]
    event=client.get('/api/v1/notifications/events?once=true',headers=auth(tokens,'worker'))
    assert f"id: {row['sequence']}" in event.text
    resumed=client.get('/api/v1/notifications/events?once=true',headers={**auth(tokens,'worker'),'Last-Event-ID':str(row['sequence'])})
    assert resumed.status_code==200 and 'event: notification' not in resumed.text
    assert client.get('/api/v1/notifications/events?once=true',headers={**auth(tokens,'worker'),'Last-Event-ID':'invalid'}).status_code==422
    assert client.put('/api/v1/notifications/'+row['notification_id']+'/read',headers=auth(tokens,'other')).status_code==404
    for _ in range(2):
        assert client.put('/api/v1/notifications/'+row['notification_id']+'/read',headers=auth(tokens,'worker')).status_code==200
    assert client.get('/api/v1/notifications?unread_only=true',headers=auth(tokens,'worker')).json()['total']==0


def test_login_does_not_trust_browser_roles_or_return_passwords(access):
    client,store,admin,worker,other,tokens=access
    assert client.get('/api/v1/auth/me').status_code==401
    me=client.get('/api/v1/auth/me',headers={**auth(tokens,'worker'),'X-User-Role':'admin'})
    assert me.json()['role']=='worker' and 'password' not in me.text
    assert client.get('/api/v1/admin/users',headers=auth(tokens,'worker')).status_code==403
    assert client.get('/api/v1/admin/assessments/incomplete',headers=auth(tokens,'worker')).status_code==403
    assert client.get('/api/v1/sites').status_code==401
    assert client.get('/api/v1/capabilities').json()['user_access']['workflow_enforced'] is True
    with store.engine.connect() as c:
        stored=str(list(c.execute(select(users)).mappings()))+str(list(c.execute(select(sessions)).mappings()))
    assert PASSWORD not in stored and tokens['worker'] not in stored


def test_logout_expiry_disabled_accounts_and_server_side_role_changes(access):
    client,store,admin,worker,other,tokens=access
    assert client.post('/api/v1/auth/logout',headers=auth(tokens,'worker')).status_code==200
    assert client.get('/api/v1/auth/me',headers=auth(tokens,'worker')).status_code==401
    store.clock=lambda:10**10
    assert client.get('/api/v1/auth/me',headers=auth(tokens)).status_code==401
    import time
    store.clock=time.time
    with store.transaction() as c:c.execute(update(users).where(users.c.user_id==other['user_id']).values(active=0))
    assert client.get('/api/v1/auth/me',headers=auth(tokens,'other')).status_code==401
    with store.transaction() as c:c.execute(update(users).where(users.c.user_id==admin['user_id']).values(role='worker'))
    assert client.get('/api/v1/admin/users',headers=auth(tokens)).status_code==403


def test_persistent_login_throttle_and_generic_failure(access):
    client,store,*_=access
    for _ in range(5):
        response=client.post('/api/v1/auth/login',json={'username':'missing','password':'wrong'})
        assert response.status_code==401 and 'wrong' not in response.text
    assert client.post('/api/v1/auth/login',json={'username':'missing','password':'wrong'}).status_code==429
    old=store.clock;store.clock=lambda:old()+301
    assert client.post('/api/v1/auth/login',json={'username':'missing','password':'wrong'}).status_code==401


def test_admin_only_export_and_both_roles_can_read_shared_assessments(access):
    client,store,admin,worker,other,tokens=access
    document=draft(client,tokens,'saved')
    assert client.get('/api/v1/assessments/'+document['assessment_id'],headers=auth(tokens,'worker')).status_code==200
    response=client.get('/api/v1/assessments/'+document['assessment_id']+'/export.xlsx?expected_version=1',headers=auth(tokens,'worker'))
    assert response.status_code==403
    assert client.get('/api/v1/assessments/'+document['assessment_id']+'/export.xlsx?expected_version=1',headers=auth(tokens)).status_code==200
    assert client.get('/api/v1/admin/assessments/incomplete',headers=auth(tokens)).json()['items']==[]
    assert send(access,document).status_code==409


def test_notification_targeting_deduplication_read_idor_and_sse(access):
    client,store,admin,worker,other,tokens=access;document=draft(client,tokens)
    assert send(access,document,who='worker').status_code==403
    first=send(access,document);assert first.status_code==201,first.text
    replay=send(access,document);assert replay.json()==first.json()
    assert replay.json()['external_push_sent'] is False and replay.json()['assessment_modified'] is False
    inbox=client.get('/api/v1/notifications',headers=auth(tokens,'worker')).json()
    assert inbox['unread_count']==1 and len(inbox['items'])==1
    nid=inbox['items'][0]['notification_id']
    assert client.get('/api/v1/notifications',headers=auth(tokens,'other')).json()['items']==[]
    assert client.put('/api/v1/notifications/'+nid+'/read',headers=auth(tokens,'other')).status_code==404
    before=client.get('/api/v1/assessments/'+document['assessment_id'],headers=auth(tokens)).json()
    read=client.put('/api/v1/notifications/'+nid+'/read',headers=auth(tokens,'worker'))
    assert read.status_code==200
    assert client.put('/api/v1/notifications/'+nid+'/read',headers=auth(tokens,'worker')).json()==read.json()
    assert client.get('/api/v1/notifications',headers=auth(tokens,'worker')).json()['unread_count']==0
    event=client.get('/api/v1/notifications/events?once=true',headers=auth(tokens,'worker'))
    assert 'event: notification' in event.text and nid in event.text
    assert client.get('/api/v1/notifications/events?once=true',headers=auth(tokens,'other')).text==''
    assert client.get('/api/v1/assessments/'+document['assessment_id'],headers=auth(tokens)).json()==before
    assert send(access,document,recipients=[other['user_id']]).status_code==409
    assert send(access,{**document,'version':99},key='stale-version-test').status_code==409
    assert send(access,document,key='admin-target-test',recipients=[admin['user_id']]).status_code==201
    own=client.get('/api/v1/notifications',headers=auth(tokens)).json()
    assert len(own['items'])==1 and own['items'][0]['recipient_id']==admin['user_id']


def test_all_role_recipient_directory_is_paged_and_excludes_disabled_accounts(access):
    client,store,admin,worker,other,tokens=access
    with store.transaction() as c:c.execute(update(users).where(users.c.user_id==other['user_id']).values(active=0))
    result=client.get('/api/v1/admin/users?role=all&limit=1',headers=auth(tokens)).json()
    assert result['total']==3 and len(result['items'])==1
    second=client.get('/api/v1/admin/users?role=all&limit=1&offset=1',headers=auth(tokens)).json()
    third=client.get('/api/v1/admin/users?role=all&limit=1&offset=2',headers=auth(tokens)).json()
    assert len({result['items'][0]['user_id'],second['items'][0]['user_id'],third['items'][0]['user_id']})==3
    workspace=client.get('/api/v1/workspace',headers=auth(tokens)).json()
    assert workspace['notifications']['recipient_directory_url']=='/api/v1/admin/users?role=all'
    document=draft(client,tokens)
    assert send(access,document,key='disabled-target',recipients=[other['user_id']]).status_code==422
    assert send(access,document,key='missing-target-1',recipients=['missing']).status_code==422
    assert client.get('/api/v1/admin/users?role=all',headers=auth(tokens,'worker')).status_code==403


def test_accounts_cannot_be_created_by_worker_or_self_registration(access):
    client,store,admin,worker,other,tokens=access
    body={'username':'new','password':PASSWORD,'display_name':'합성 계정','role':'admin'}
    assert client.post('/api/v1/admin/users',json=body,headers=auth(tokens,'worker')).status_code==403
    response=client.post('/api/v1/admin/users',json=body,headers=auth(tokens))
    assert response.status_code==201 and 'password' not in response.text
    assert client.post('/api/v1/admin/users',json=body,headers=auth(tokens)).status_code==409


def test_password_whitespace_is_not_silently_changed_and_sessions_survive_new_store(access):
    client,store,admin,worker,other,tokens=access
    password='  significant-password-spaces  '
    body={'username':'spaceuser','password':password,'display_name':'합성','role':'worker'}
    assert client.post('/api/v1/admin/users',json=body,headers=auth(tokens)).status_code==201
    assert client.post('/api/v1/auth/login',json={'username':'spaceuser','password':password.strip()}).status_code==401
    assert client.post('/api/v1/auth/login',json={'username':'spaceuser','password':password}).status_code==200
    another=AccessStore(store.engine.url,test=True)
    assert another.authenticate('Bearer '+tokens['worker'])['user_id']==worker['user_id']
    another.engine.dispose()
    body.update(username='spacesonly',display_name='   ')
    assert client.post('/api/v1/admin/users',json=body,headers=auth(tokens)).status_code==422


def test_disabled_feature_and_explicit_legacy_mode_do_not_grant_admin_access(tmp_path):
    db=Database.for_test(tmp_path/'business.sqlite');app=create_app(database=db,api_key=KEY)
    with TestClient(app,headers={'X-Project-Key':KEY}) as client:
        assert client.get('/api/v1/sites').status_code==200
        assert client.get('/api/v1/capabilities').json()['user_access']['configured'] is False
        assert client.get('/api/v1/admin/users').status_code==503
    with pytest.raises(RuntimeError,match='configured first'):
        create_app(database=db,api_key=KEY,enforce_user_auth=True)
    db.close()


def test_access_updates_revoke_sessions_reject_stale_values_and_preserve_last_admin(access):
    client,store,admin,worker,other,tokens=access
    body={'role':'worker','active':False,'expected_role':'worker','expected_active':True}
    target='/api/v1/admin/users/'+worker['user_id']
    assert client.put(target,headers=auth(tokens,'other'),json=body).status_code==403
    assert client.put(target,headers=auth(tokens),json=body).status_code==200
    assert client.get('/api/v1/auth/me',headers=auth(tokens,'worker')).status_code==401
    assert client.put(target,headers=auth(tokens),json=body).status_code==409
    assert client.put('/api/v1/admin/users/'+admin['user_id'],headers=auth(tokens),json={
        'role':'worker','active':True,'expected_role':'admin','expected_active':True}).status_code==409
