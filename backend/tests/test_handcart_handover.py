import json
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from app.team_continuity import create_router
from app.public_password_gateway import create_public_gateway
from scripts.team_continuity import router_arguments, gateway_port_for_router
from scripts.check_startup_paths import check
from test_startup_path_preflight import runtime


def upstream(seen):
    def reply(request):
        seen.append(request)
        if request.url.path.endswith('/auth/login'):return httpx.Response(200,json={'access_token':'real-session'})
        if request.url.path.endswith('/auth/me'):
            return httpx.Response(200 if request.headers.get('authorization')=='Bearer real-session' else 401,json={'role':'worker'})
        if request.url.path.endswith('/tbm/api/status'):return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'database':'mysql','token':'worker-'+str(request.url.port)}).encode()),headers={'content-type':'application/json'})
        return httpx.Response(200,stream=httpx.ByteStream(str(request.url.port).encode()))
    return reply


def test_private_handover_routes_existing_tokens_and_new_requests_without_restarting_workers():
    seen=[]
    app=create_router(api_target='http://127.0.0.1:8070',port=8073,tbm_target='http://127.0.0.1:8072',frontend_from_api=True,transport=httpx.MockTransport(upstream(seen)))
    with TestClient(app) as c:
        assert c.post('/tbm/api/documents',content=b'original-preview',headers={'X-TBM-Token':'worker-8057'}).text=='8057'
        assert seen[-1].content==b'original-preview'
        assert c.post('/tbm/api/preview',content=b'new-input',headers={'X-TBM-Token':'worker-8072'}).text=='8072'
        assert c.get('/tbm/api/status').json()['token']=='worker-8072'
        for path in ['/','/api/v1/capabilities','/assets/main.js']:
            assert c.get(path).text=='8070'
    assert gateway_port_for_router(8073)==8070
    args=router_arguments({'tbm_port':8072,'router_port':8073,'frontend_from_api':True})
    assert args[args.index('--tbm-target')+1]=='http://127.0.0.1:8072'


@pytest.mark.parametrize('change',[{'port':8042,'api_target':'http://127.0.0.1:8040'}, {'port':8071}, {'tbm_target':'http://127.0.0.1:8057'}, {'frontend_from_api':False}])
def test_handcart_handover_rejects_unreviewed_pairs(change):
    values=dict(api_target='http://127.0.0.1:8070',port=8073,tbm_target='http://127.0.0.1:8072',frontend_from_api=True)
    values.update(change)
    with pytest.raises(ValueError):create_router(**values)


def test_public_handover_authenticates_before_using_old_worker_hint(tmp_path):
    (tmp_path/'index.html').write_text('<main>unchanged frontend</main>')
    seen=[];origin='https://desktop-dvrjegp.tailf0cb1c.ts.net:10000'
    app=create_public_gateway(api_origin='http://127.0.0.1:8005',project_key='private-test',frontend=tmp_path,tbm_origin='http://127.0.0.1:8072',legacy_tbm_origin='http://127.0.0.1:8057',transport=httpx.MockTransport(upstream(seen)))
    with TestClient(app,base_url=origin,client=('127.0.0.1',52000)) as c:
        c.headers['Origin']=origin
        assert c.post('/tbm/api/documents',json={'preview_id':'prior'},headers={'X-TBM-Token':'worker-8057'}).status_code==401
        assert all(r.url.path.endswith('/auth/me') for r in seen)
        c.post('/api/v1/auth/login',json={})
        for token,port in [('worker-8057',8057),('worker-8072',8072),('forged',8072)]:
            response=c.post('/tbm/api/documents',json={'preview_id':'unchanged'},headers={'X-TBM-Token':token})
            assert response.text==str(port)
            assert seen[-1].headers['x-tbm-token']=='worker-'+str(port)
            assert seen[-1].headers['origin']=='http://127.0.0.1:'+str(port)
            assert seen[-1].content==b'{"preview_id":"unchanged"}'
        assert c.get('/tbm/api/status').json()['token']=='worker-8072'
    with pytest.raises(ValueError):
        create_public_gateway(api_origin='http://127.0.0.1:8005',project_key='private-test',frontend=tmp_path,tbm_origin='http://127.0.0.1:9999',legacy_tbm_origin='http://127.0.0.1:8057')


def test_handcart_startup_keeps_the_existing_frontend(runtime):
    p=runtime/'team-continuity-1119/startup.json';d=json.loads(p.read_text());d.update(tbm_port=8072,router_port=8073,frontend_from_api=True);p.write_text(json.dumps(d))
    p=runtime/'release.json';d=json.loads(p.read_text());d['gateway_port']=8070;p.write_text(json.dumps(d))
    assert check(runtime)['ready']
