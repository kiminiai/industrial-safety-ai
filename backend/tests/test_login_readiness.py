"""Front-end-independent login mode and role permission boundaries."""
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.team_identity import assertion
from test_access_api import access,auth,PASSWORD
from conftest import KEY
from scripts.provision_login_database import root_url


@pytest.mark.parametrize('required',[False,True])
def test_login_modes_and_workspace_permissions_match_enforced_routes(access,monkeypatch,required):
    client,store,admin,worker,other,tokens=access
    secret='synthetic-login-readiness-secret-for-tests'
    monkeypatch.setenv('TEAM_IDENTITY_ENABLED','1');monkeypatch.setenv('TEAM_IDENTITY_SECRET',secret)
    monkeypatch.setenv('PASSWORD_LOGIN_ENABLED','1');monkeypatch.setenv('PASSWORD_LOGIN_REQUIRED',str(int(required)))
    with TestClient(create_app(database=client.app.state.repository.db,api_key=KEY,access_store=store,enforce_user_auth=True),
                    headers={'X-Project-Key':KEY,**assertion('admin',secret)}) as c:
        caps=c.get('/api/v1/capabilities').json()['user_access']
        assert caps['password_login_required'] is required
        assert caps['identity_mode']==('password' if required else 'tailscale_or_password')
        assert caps['roles']==['admin','worker','developer']
        assert caps['session_lifetime_seconds']==28800
        # Operational readiness is outside the authenticated business router.
        assert c.get('/ready').status_code == 200
        for endpoint in ('/auth/me','/workspace','/sites','/admin/overview'):
            assert c.get('/api/v1'+endpoint).status_code==(401 if required else 200)
        for role in ('admin','worker','developer'):
            response=c.post(caps['login_url'],json={'username':role,'password':PASSWORD,'role':role})
            assert response.status_code==200
            headers={'Authorization':'Bearer '+response.json()['access_token']}
            entry=c.get('/api/v1/workspace',headers=headers).json()
            assert entry['user']['role']==role
            assert entry['permissions']=={
                'assessment_export':role in ('admin','developer'),
                'admin_overview':role=='admin','manage_users':role=='admin','send_reminders':role=='admin',
                'telemetry_export':role=='developer','measurement_tools':role=='developer'}
            assert c.get('/api/v1/admin/overview',headers=headers).status_code==(200 if role=='admin' else 403)
            assert c.get('/api/v1/assessments/missing/export.xlsx?expected_version=1',headers=headers).status_code==(403 if role=='worker' else 404)
            assert c.post(caps['logout_url'],headers=headers).status_code==200
            assert c.get('/api/v1/sites',headers=headers).status_code==401
        assert c.get('/api/v1/workspace',headers={'Authorization':'Bearer invalid'}).status_code==401


@pytest.mark.parametrize('enabled,enforced,required',[('0',True,'1'),('1',False,'1'),('1',True,'yes')])
def test_incomplete_required_login_configuration_fails_closed(access,monkeypatch,enabled,enforced,required):
    client,store,*_=access
    monkeypatch.setenv('PASSWORD_LOGIN_ENABLED',enabled);monkeypatch.setenv('PASSWORD_LOGIN_REQUIRED',required)
    with pytest.raises(RuntimeError):
        create_app(database=client.app.state.repository.db,api_key=KEY,access_store=store,enforce_user_auth=enforced)


def test_legacy_workspace_reports_actual_non_enforced_export_permission(access):
    client,store,*_,tokens=access
    with TestClient(create_app(database=client.app.state.repository.db,api_key=KEY,access_store=store,enforce_user_auth=False),
                    headers={'X-Project-Key':KEY,**auth(tokens,'worker')}) as c:
        assert c.get('/api/v1/workspace').json()['permissions']['assessment_export'] is True
        assert c.get('/api/v1/assessments/missing/export.xlsx?expected_version=1').status_code==404


def test_existing_mysql_environment_is_read_without_copying_secret(tmp_path):
    p=tmp_path/'mysql.env'
    p.write_text("MYSQL_HOST=127.0.0.1\nMYSQL_PORT=13306\nMYSQL_ROOT_PASSWORD='synthetic-only'\n",encoding='utf-8')
    settings={};url=root_url(settings,{'mysql_port':13306},p)
    assert url.password=='synthetic-only' and url.host=='127.0.0.1' and url.port==13306
    assert settings=={} and p.read_text(encoding='utf-8').endswith("'synthetic-only'\n")


@pytest.mark.parametrize('content',[
    'MYSQL_HOST=elsewhere\nMYSQL_PORT=13306\nMYSQL_ROOT_PASSWORD=synthetic-only',
    'MYSQL_HOST=127.0.0.1\nMYSQL_PORT=3306\nMYSQL_ROOT_PASSWORD=synthetic-only',
    'MYSQL_HOST=127.0.0.1\nMYSQL_PORT=13306',
    'MYSQL_HOST=127.0.0.1\nMYSQL_PORT=13306\nMYSQL_ROOT_PASSWORD=a\nMYSQL_ROOT_PASSWORD=b'])
def test_admin_environment_must_match_existing_local_endpoint(tmp_path,content):
    p=tmp_path/'mysql.env';p.write_text(content,encoding='utf-8')
    with pytest.raises(ValueError):root_url({},{'mysql_port':13306},p)
