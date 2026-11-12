import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app import team_gateway as gateway

PUBLIC = 'https://test-device.test-tailnet.ts.net'
KEY = 'synthetic-project-key-server-side-only-12345'


def settings(tmp_path, **changes):
    dist = tmp_path/'dist'
    dist.mkdir(exist_ok=True)
    (dist/'index.html').write_text('<div id="root">synthetic-ui</div>')
    (dist/'assets').mkdir(exist_ok=True)
    (dist/'assets/app.js').write_text('console.log("synthetic");')
    return gateway.GatewaySettings(**(dict(public_origin=PUBLIC,api_origin='http://127.0.0.1:8000',
        project_key=KEY,allowed_logins=['member@example.test'],dist=dist)|changes))


def headers(**changes):
    return {'Host':'test-device.test-tailnet.ts.net','Tailscale-User-Login':'member@example.test',**changes}


@pytest.mark.parametrize('changes',[
    {'public_origin':'http://test-device.test-tailnet.ts.net'},
    {'public_origin':'https://external.example'}, {'public_origin':PUBLIC+'/'},
    {'api_origin':'http://external.example:8000'}, {'api_origin':'http://127.0.0.1:8000/path'},
    {'allowed_logins':[]}, {'project_key':'short'},
])
def test_configuration_cannot_expose_an_arbitrary_upstream_or_empty_access_list(tmp_path,changes):
    with pytest.raises(ValueError):settings(tmp_path,**changes)


@pytest.mark.parametrize('request_headers',[
    {}, {'Host':'test-device.test-tailnet.ts.net'}, headers(**{'Tailscale-User-Login':'unknown@example.test'}),
    headers(Host='localhost:8040'), headers(Origin='https://attacker.example'),
    headers(**{'Sec-Fetch-Site':'cross-site'}),
])
def test_rejects_unauthorized_host_identity_and_cross_site_before_api_access(tmp_path,request_headers):
    def fail(request):pytest.fail('Denied request reached backend')
    app=gateway.make_gateway(settings(tmp_path),transport=httpx.MockTransport(fail))
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        response=client.get('/api/v1/capabilities',headers=request_headers)
        assert response.status_code==403 and KEY not in response.text


def test_identity_headers_from_a_nonlocal_socket_are_not_trusted(tmp_path):
    app=gateway.make_gateway(settings(tmp_path))
    with TestClient(app,client=('100.64.0.12',1234)) as client:
        assert client.get('/',headers=headers()).status_code==403


def test_api_calls_inject_only_server_key_and_preserve_download_contract(tmp_path):
    seen=[]
    def api(request):
        seen.append(request)
        assert request.url.host=='127.0.0.1'
        assert request.headers['x-project-key']==KEY
        assert 'cookie' not in request.headers and 'tailscale-user-login' not in request.headers
        return httpx.Response(200,content=b'PK-synthetic-workbook',headers={
            'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'Content-Disposition':'attachment; filename="synthetic.xlsx"',
            'X-Request-ID':'synthetic-request','Access-Control-Allow-Origin':'*','Set-Cookie':'unexpected=1'})
    app=gateway.make_gateway(settings(tmp_path),transport=httpx.MockTransport(api))
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        assert client.post('/api/v1/assessments',headers=headers(),json={}).status_code==403
        response=client.post('/api/v1/assessments?mode=test',headers=headers(Origin=PUBLIC,
            **{'X-Project-Key':'forged','Cookie':'private-cookie','Idempotency-Key':'synthetic-001'}),json={'title':'합성'})
        assert response.status_code==200 and response.content==b'PK-synthetic-workbook'
        assert 'synthetic.xlsx' in response.headers['content-disposition']
        assert response.headers['x-request-id']=='synthetic-request'
        assert 'set-cookie' not in response.headers and 'access-control-allow-origin' not in response.headers
        assert response.headers['x-frame-options']=='DENY' and response.headers['cache-control']=='no-store'
        assert KEY not in response.text and len(seen)==1
        assert seen[0].headers['idempotency-key']=='synthetic-001'
        assert json.loads(seen[0].content)=={'title':'합성'}


def test_spa_reload_and_assets_never_reveal_private_files_or_project_key(tmp_path):
    (tmp_path/'private-config.json').write_text('private-value')
    app=gateway.make_gateway(settings(tmp_path))
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        for path in ('/','/assessment/new','/assessments/a/history'):
            reply=client.get(path,headers=headers())
            assert reply.status_code==200 and 'synthetic-ui' in reply.text and KEY not in reply.text
        assert client.get('/assets/app.js',headers=headers()).status_code==200
        assert client.get('/assets/missing.js',headers=headers()).status_code==404
        assert client.get('/.env',headers=headers()).status_code==404
        assert client.get('/api/private',headers=headers()).status_code==404
        assert 'private-value' not in client.get('/%2e%2e/private-config.json',headers=headers()).text


def test_bounded_upload_and_upstream_failure_do_not_leak_internal_errors(tmp_path,monkeypatch):
    monkeypatch.setattr(gateway,'MAX_REQUEST',8)
    app=gateway.make_gateway(settings(tmp_path),transport=httpx.MockTransport(
        lambda request: (_ for _ in ()).throw(httpx.ConnectError('private internal error',request=request))))
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        assert client.post('/api/v1/drafts',headers=headers(Origin=PUBLIC),content=b'x'*9).status_code==413
        response=client.get('/ready',headers=headers())
        assert response.status_code==502 and 'private internal error' not in response.text
