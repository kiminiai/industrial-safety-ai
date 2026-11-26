import httpx
import pytest
from fastapi.testclient import TestClient
from app.public_guest_sessions import GuestSessions
from app.public_password_gateway import create_public_gateway,ORIGIN

@pytest.fixture
def setup(tmp_path):
    count=[]
    def factory():
        token='guest-'+str(len(count));count.append(token)
        return {'access_token':token,'user':{'user_id':token,'username':token,'role':'worker','display_name':'QR 방문자'}}
    ledger=GuestSessions(tmp_path/'sessions.sqlite',factory)
    (tmp_path/'index.html').write_text('<html><head><script type="module" crossorigin src="/assets/app.js"></script></head></html>')
    calls=[]
    def reply(req):
        calls.append(req)
        if req.url.path.endswith('/auth/me'):
            token=req.headers.get('authorization','')[7:]
            return httpx.Response(200 if ledger.user(token) else 401,json=ledger.user(token) or {})
        if req.url.path=='/api/v1/sites':return httpx.Response(201,json={'site_id':'site-'+req.headers['authorization'][7:],'name':'my site'})
        if req.url.path.startswith('/api/v1/sites/'):return httpx.Response(200,json={'site_id':req.url.path.split('/')[-1],'name':'my site'})
        return httpx.Response(200,json={'ok':True})
    app=create_public_gateway(api_origin='http://127.0.0.1:8003',project_key='private',frontend=tmp_path,
        transport=httpx.MockTransport(reply),guest_sessions=ledger)
    with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',1234)) as c:
        c.headers['Origin']=ORIGIN
        yield c,ledger,calls

def test_auto_session_without_password_and_cookie_reuse(setup):
    c,ledger,_=setup
    first=c.post('/public/session').json()
    assert first['user']['role']=='worker' and 'password' not in str(first)
    assert c.post('/public/session').json()==first
    assert ledger.user(first['access_token'])==first['user']

def test_existing_app_bootstraps_home_without_login_ui(setup):
    c,_,_=setup
    assert 'src="/public/bootstrap.js"' in c.get('/').text
    js=c.get('/public/bootstrap.js').text
    assert "'/homepage'" in js and 'await import("/assets/app.js")' in js
    assert 'safemate-auth-token' in js

def test_two_phones_have_separate_lists_and_direct_id_access(setup):
    c,ledger,_=setup
    a=c.post('/public/session').json()['access_token']
    assert c.get('/api/v1/sites').json()['items']==[]
    site=c.post('/api/v1/sites',json={'name':'first'}).json()['site_id']
    assert ledger.own(a,'sites',site)
    c.cookies.clear()
    b=c.post('/public/session').json()['access_token'];assert a!=b
    assert c.get('/api/v1/sites').json()['items']==[]
    assert c.get('/api/v1/sites/'+site).status_code==403
    assert c.post('/api/v1/assessments',json={'site_id':site}).status_code==403

@pytest.mark.parametrize('path',['/api/v1/admin/users','/api/v1/data/summary','/api/v1/hazards','/api/v1/assessments/foreign/export.xlsx','/tbm/api/documents/foreign/export.pptx'])
def test_guest_cannot_access_team_or_other_documents(setup,path):
    c,_,_=setup;c.post('/public/session')
    assert c.get(path).status_code==403

def test_team_bearer_does_not_enter_guest_interface(setup):
    c,_,_=setup;c.post('/public/session')
    assert c.get('/api/v1/auth/me',headers={'Authorization':'Bearer team-token'}).status_code==403

def test_selected_source_and_run_ids_must_belong_to_session(setup):
    c,ledger,_=setup;t=c.post('/public/session').json()['access_token']
    assert not ledger.permitted(t,'api/v1/drafts','POST',{'chunk_ids':['foreign']})
    ledger.record(t,{'evidence':{'chunk_id':'my-chunk'},'run_id':'my-run'})
    assert ledger.permitted(t,'api/v1/drafts','POST',{'chunk_ids':['my-chunk']})
    assert ledger.permitted(t,'api/v1/drafts/my-run/assessment-preview','POST',{})
    assert not ledger.permitted(t,'api/v1/drafts/foreign/assessment-preview','POST',{})


def test_bodyless_list_never_consumes_mobile_receive_stream(setup, monkeypatch):
    from starlette.requests import Request, ClientDisconnect
    c,ledger,_=setup
    c.post('/public/session')
    async def disconnected(self):
        raise ClientDisconnect()
        yield b''
    monkeypatch.setattr(Request,'stream',disconnected)
    r=c.get('/api/v1/assessments?limit=10&offset=0')
    assert r.status_code==200 and r.json()['items']==[]


def test_truncated_write_is_json_and_never_forwarded(setup,monkeypatch):
    from starlette.requests import Request, ClientDisconnect
    c,ledger,calls=setup
    c.post('/public/session')
    async def disconnected(self):
        yield b'{"name":'
        raise ClientDisconnect()
    monkeypatch.setattr(Request,'stream',disconnected)
    before=len([r for r in calls if r.method=='POST'])
    r=c.post('/api/v1/sites',content=b'{"name":')
    assert r.status_code==499 and r.json()['error']['code']=='CLIENT_DISCONNECTED'
    assert len([r for r in calls if r.method=='POST'])==before


def test_owned_list_failure_returns_json_not_plain_server_error(setup):
    c,ledger,_=setup
    token=c.post('/public/session').json()['access_token']
    ledger.record(token,{'assessment_id':'owned'})
    def failed(req):
        if req.url.path.endswith('/auth/me'):return httpx.Response(200,json=ledger.user(token))
        return httpx.Response(500,text='Internal Server Error')
    c.app.state.client._transport=httpx.MockTransport(failed)
    r=c.get('/api/v1/assessments')
    assert r.status_code==503 and r.json()['error']['code']=='QR_LIST_UNAVAILABLE'
