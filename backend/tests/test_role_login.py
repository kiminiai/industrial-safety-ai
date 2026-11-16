from fastapi.testclient import TestClient
from app.main import create_app
from app.team_identity import assertion
from test_access_api import access,auth,PASSWORD
from conftest import KEY


def test_selected_role_never_grants_a_different_database_role(access):
    client,store,admin,worker,other,tokens=access
    wrong=client.post('/api/v1/auth/login',json={'username':'worker','password':PASSWORD,'role':'admin'})
    assert wrong.status_code==401 and wrong.json()['error']['code']=='LOGIN_FAILED'
    login=client.post('/api/v1/auth/login',json={'username':'worker','password':PASSWORD,'role':'worker'})
    assert login.status_code==200 and login.json()['user']['role']=='worker'
    assert client.post('/api/v1/auth/login',json={'username':'worker','password':PASSWORD,'role':'owner'}).status_code==422


def test_password_identity_takes_precedence_over_gateway_admin_without_invalid_token_fallback(access,monkeypatch):
    client,store,admin,worker,other,tokens=access
    secret='synthetic-team-identity-secret-for-test'
    monkeypatch.setenv('TEAM_IDENTITY_ENABLED','1');monkeypatch.setenv('TEAM_IDENTITY_SECRET',secret)
    monkeypatch.setenv('PASSWORD_LOGIN_ENABLED','1')
    app=create_app(database=client.app.state.repository.db,api_key=KEY,access_store=store,enforce_user_auth=True)
    with TestClient(app,headers={'X-Project-Key':KEY,**assertion('admin',secret)}) as hybrid:
        assert hybrid.get('/api/v1/auth/me').json()['role']=='admin'
        logged=hybrid.post('/api/v1/auth/login',json={'username':'worker','password':PASSWORD,'role':'worker'})
        assert logged.status_code==200
        h={'Authorization':'Bearer '+logged.json()['access_token']}
        assert hybrid.get('/api/v1/auth/me',headers=h).json()['role']=='worker'
        assert hybrid.get('/api/v1/admin/overview',headers=h).status_code==403
        assert hybrid.get('/api/v1/auth/me',headers={'Authorization':'Bearer invalid'}).status_code==401
        assert hybrid.post('/api/v1/auth/logout',headers=h).json()['logged_out'] is True
        assert hybrid.get('/api/v1/auth/me',headers=h).status_code==401
        assert hybrid.get('/api/v1/notifications/events?once=true',headers=h).status_code==401
        assert hybrid.get('/api/v1/capabilities').json()['user_access']['identity_mode']=='tailscale_or_password'
