import httpx
from fastapi.testclient import TestClient
from sqlalchemy import update
from app.access_store import AccessStore,users
from app.db import Database
from app.main import create_app
from app.team_identity import assertion
from app import team_gateway as gateway
from test_team_gateway import settings,headers
from conftest import KEY

SECRET='synthetic-gateway-identity-secret-only-123456'


def test_team_identity_needs_no_password_and_rejects_forgery_expiry_and_disabled_user(tmp_path,monkeypatch):
    monkeypatch.setenv('TEAM_IDENTITY_ENABLED','1');monkeypatch.setenv('TEAM_IDENTITY_SECRET',SECRET)
    store=AccessStore('sqlite:///'+str(tmp_path/'access.sqlite'),test=True);store.initialize()
    worker=store.create_user('member@example.test','unused-synthetic-secret-only','합성 실무자','worker')
    store.create_user('owner@example.test','unused-synthetic-secret-only','합성 관리자','admin')
    db=Database.for_test(tmp_path/'business.sqlite')
    with TestClient(create_app(database=db,api_key=KEY,access_store=store),headers={'X-Project-Key':KEY}) as client:
        who=assertion('member@example.test',SECRET)
        assert client.get('/api/v1/sites').status_code==200
        assert client.get('/api/v1/auth/me',headers=who).json()['role']=='worker'
        assert client.get('/api/v1/notifications',headers=who).status_code==200
        assert client.get('/api/v1/admin/users',headers=who).status_code==403
        assert client.get('/api/v1/admin/users',headers=assertion('owner@example.test',SECRET)).status_code==200
        assert client.get('/api/v1/auth/me',headers={**who,'X-Team-Identity':'owner@example.test'}).status_code==401
        assert client.get('/api/v1/auth/me',headers=assertion('member@example.test',SECRET,1)).status_code==401
        assert client.get('/api/v1/auth/me').status_code==401
        assert client.post('/api/v1/auth/login',json={'username':'member@example.test','password':'unused-synthetic-secret-only'}).status_code==404
        assert client.post('/api/v1/admin/users',headers=assertion('owner@example.test',SECRET),json={
            'username':'new','password':'synthetic-unused-password','display_name':'합성','role':'worker'}).status_code==404
        with store.transaction() as c:c.execute(update(users).where(users.c.user_id==worker['user_id']).values(active=0))
        assert client.get('/api/v1/notifications',headers=who).status_code==403
    store.engine.dispose();db.close()


def test_gateway_overwrites_forged_identity_with_approved_tailnet_user(tmp_path):
    def respond(request):
        expected=assertion('member@example.test',SECRET,int(request.headers['x-team-time']))
        assert request.headers['x-team-identity']==expected['X-Team-Identity']
        assert request.headers['x-team-signature']==expected['X-Team-Signature']
        return httpx.Response(200,json={'ok':True})
    app=gateway.make_gateway(settings(tmp_path,identity_secret=SECRET),transport=httpx.MockTransport(respond))
    with TestClient(app,client=('127.0.0.1',1)) as client:
        assert client.get('/api/v1/auth/me',headers=headers(**{'X-Team-Identity':'owner@example.test',
            'X-Team-Signature':'forged','X-Team-Time':'0'})).status_code==200
