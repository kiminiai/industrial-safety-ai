import httpx
import pytest
from fastapi.testclient import TestClient
from app.public_password_gateway import create_public_gateway, ORIGIN

@pytest.fixture
def gateway(tmp_path):
    (tmp_path/'index.html').write_text('<html>existing-real-ui</html>')
    calls=[]
    def upstream(req):
        calls.append(req)
        path=req.url.path
        if path.endswith('/auth/login'): return httpx.Response(200,json={'access_token':'valid'})
        if path.endswith('/auth/me'):
            return httpx.Response(200 if req.headers.get('authorization')=='Bearer valid' else 401,json={'role':'worker'})
        if path.endswith('/capabilities'): return httpx.Response(200,json={'user_access':{'workflow_enforced':True,'password_login_enabled':True,'password_login_required':True}})
        if path=='/tbm/api/status': return httpx.Response(200,json={'token':'internal-tbm-token'})
        return httpx.Response(200,json={'ok':True})
    app=create_public_gateway(api_origin='http://127.0.0.1:8003',project_key='private-key',frontend=tmp_path,
        tbm_origin='http://127.0.0.1:8057',transport=httpx.MockTransport(upstream))
    with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',1234),follow_redirects=False) as client:
        client.headers['Origin']=ORIGIN
        yield client,calls

def test_real_ui_without_redirect_or_tailscale(gateway):
    c,_=gateway
    r=c.get('/')
    assert r.status_code==200 and 'existing-real-ui' in r.text and 'location' not in r.headers

@pytest.mark.parametrize('path',['/api/v1/search/risk-candidates','/api/v1/assessments','/tbm/api/status','/tbm/api/documents'])
def test_anonymous_private_requests_denied(gateway,path):
    c,calls=gateway
    assert c.get(path,headers={'Tailscale-User-Login':'fake','X-Project-Key':'fake','X-TBM-Token':'fake'}).status_code==401
    assert all(req.url.path.endswith('/auth/me') for req in calls)

def test_login_cookie_and_authenticated_request(gateway):
    c,calls=gateway
    r=c.post('/api/v1/auth/login',json={'username':'synthetic','password':'synthetic'})
    assert r.status_code==200 and 'Secure' in r.headers['set-cookie'] and 'HttpOnly' in r.headers['set-cookie']
    assert c.get('/api/v1/assessments').status_code==200
    req=calls[-1]
    assert req.headers['authorization']=='Bearer valid' and req.headers['x-project-key']=='private-key'
    assert 'tailscale-user-login' not in req.headers

def test_tbm_requires_real_login_then_uses_loopback(gateway):
    c,calls=gateway
    c.post('/api/v1/auth/login',json={})
    assert c.post('/tbm/api/search',json={'work_text':'synthetic'}).status_code==200
    assert calls[-1].headers['origin']=='http://127.0.0.1:8057'
    assert calls[-1].headers['x-tbm-token']=='internal-tbm-token'

def test_cross_origin_rejected_before_upstream(gateway):
    c,calls=gateway
    assert c.post('/api/v1/auth/login',headers={'Origin':'https://evil.example'},json={}).status_code==403
    assert not calls

def test_health_checks_password_enforcement(gateway):
    c,_=gateway
    assert c.get('/gateway-health').json()['status']=='ready'

def test_unknown_host_rejected(gateway):
    c,_=gateway
    assert c.get('/',headers={'Host':'evil.example'}).status_code==403

@pytest.mark.parametrize('path',['/health','/ready'])
def test_frontend_bootstrap_returns_json_not_spa(gateway,path):
    c,calls=gateway
    response=c.get(path)
    assert response.status_code==200 and response.json()=={'ok':True}
    assert calls[-1].url.path==path
