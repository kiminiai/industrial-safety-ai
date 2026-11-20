import httpx
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.team_continuity import create_router
import pytest


def test_source_link_rollout_preserves_all_four_legacy_tokens_and_gateway():
    seen=[]
    def upstream(request):
        seen.append(request)
        if request.url.path=='/tbm/api/status':
            return httpx.Response(200,json={'database':'mysql','token':'worker-'+str(request.url.port)})
        return httpx.Response(200,stream=httpx.ByteStream(str(request.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8043',port=8050,
                    tbm_target='http://127.0.0.1:8049',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as client:
        for port in (8040,8041,8047,8048,8049):
            response=client.post('/tbm/api/preview',content=b'{"same-body":true}',
                headers={'X-TBM-Token':'worker-'+str(port),'Authorization':'Bearer same-session',
                         'Origin':'https://team.ts.net','Idempotency-Key':'unchanged-key'})
            assert response.text==str(port)
            assert seen[-1].content==b'{"same-body":true}'
            assert seen[-1].headers['authorization']=='Bearer same-session'
            assert seen[-1].headers['origin']=='https://team.ts.net'
            assert seen[-1].headers['idempotency-key']=='unchanged-key'
        for path in ('/','/assessment/new','/assets/app.js','/service-release','/api/v1/capabilities'):
            assert client.get(path).text=='8043'
        assert client.get('/team-continuity-health',headers={'Host':'127.0.0.1:8050'}).json()['status']=='ready'
        assert client.get('/team-continuity-health').status_code==404


@pytest.mark.parametrize('changes',[
    {'port':8044},{'api_target':'http://127.0.0.1:8045'},
    {'tbm_target':'http://127.0.0.1:8048'},{'frontend_from_api':False}])
def test_source_link_slot_rejects_mixed_unreviewed_topology(changes):
    options={'api_target':'http://127.0.0.1:8043','port':8050,
             'tbm_target':'http://127.0.0.1:8049','frontend_from_api':True}
    options.update(changes)
    with pytest.raises(ValueError):create_router(**options)


def test_source_link_rollout_old_inflight_request_finishes_beside_new_worker():
    started=threading.Event();finish=threading.Event()
    async def upstream(request):
        if request.url.path=='/tbm/api/status':
            if request.url.port==8047:raise httpx.ConnectError('retired worker offline',request=request)
            return httpx.Response(200,json={'database':'mysql','token':'worker-'+str(request.url.port)})
        if request.url.port==8048 and request.url.path=='/tbm/api/preview':
            started.set()
            while not finish.is_set():await asyncio.sleep(.005)
        return httpx.Response(200,stream=httpx.ByteStream(str(request.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8043',port=8050,
                    tbm_target='http://127.0.0.1:8049',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as client,ThreadPoolExecutor() as pool:
        pending=pool.submit(client.post,'/tbm/api/preview',headers={'X-TBM-Token':'worker-8048'})
        try:
            assert started.wait(2)
            assert client.post('/tbm/api/intake',headers={'X-TBM-Token':'worker-8049'}).text=='8049'
        finally:finish.set()
        assert pending.result(timeout=2).text=='8048'
    from scripts.team_continuity import router_arguments
    args=router_arguments({'router_port':8050,'tbm_port':8049,'frontend_from_api':True})
    assert args[args.index('--api-target')+1]=='http://127.0.0.1:8043'
    assert args[args.index('--tbm-target')+1]=='http://127.0.0.1:8049'
    assert '--frontend-from-api' in args


def test_parallel_rollout_keeps_previous_active_tbm_token():
    def upstream(r):
        if r.url.path=='/tbm/api/status':
            return httpx.Response(200,json={'database':'mysql','token':'worker-'+str(r.url.port)})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8043',port=8044,
                    tbm_target='http://127.0.0.1:8048',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as c:
        for port in (8040,8041,8047):
            assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'worker-'+str(port)}).text==str(port)
        assert c.post('/tbm/api/intake',headers={'X-TBM-Token':'new-token'}).text=='8048'
        assert c.get('/').text=='8043'
    from scripts.team_continuity import router_arguments
    assert 'http://127.0.0.1:8048' in router_arguments({'router_port':8044,'tbm_port':8048})


def test_backend_rollout_changes_only_api_target():
    def upstream(r):
        if r.url.path=='/tbm/api/status':return httpx.Response(200,json={'token':'old-token','database':'mysql'})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8043',port=8044,transport=httpx.MockTransport(upstream))) as c:
        assert c.get('/api/v1/capabilities').text=='8043'
        assert c.get('/service-release').text=='8043'
        assert c.get('/assets/app.js').text=='8041'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'old-token'}).text=='8040'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'new-token'}).text=='8041'


def test_unreviewed_backend_rollout_target_rejected():
    with pytest.raises(ValueError):create_router(api_target='https://unreviewed.invalid')
    with pytest.raises(ValueError):create_router(port=9999)

def test_api_identity_and_tbm_token_stay_with_original_worker():
    calls=[]
    def upstream(r):
        calls.append(r)
        if r.url.path=='/tbm/api/status':return httpx.Response(200,json={'token':'old-token','database':'mysql'})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(transport=httpx.MockTransport(upstream)),base_url='https://team.ts.net') as c:
        assert c.get('/api/v1/assessments',headers={'Authorization':'Bearer private','Tailscale-User-Login':'member'}).text=='8040'
        assert calls[-1].headers['authorization']=='Bearer private' and calls[-1].headers['tailscale-user-login']=='member'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'old-token'}).text=='8040'
        assert c.post('/tbm/api/intake',headers={'X-TBM-Token':'new-token'}).text=='8041'
        assert c.get('/assets/app.js').text=='8041'

def test_team_access_rejection_is_preserved():
    def upstream(r):return httpx.Response(403,stream=httpx.ByteStream(b'{"error":{"code":"TEAM_ACCESS_DENIED"}}'),headers={'Content-Type':'application/json'})
    with TestClient(create_router(transport=httpx.MockTransport(upstream))) as c:
        r=c.get('/api/v1/assessments');assert r.status_code==403 and r.json()['error']['code']=='TEAM_ACCESS_DENIED'

def test_inflight_old_tbm_request_finishes_while_new_intake_is_available():
    started=threading.Event();finish=threading.Event()
    async def upstream(r):
        if r.url.path=='/tbm/api/status':return httpx.Response(200,json={'token':'old-token','database':'mysql'})
        if r.url.path=='/tbm/api/preview':
            started.set()
            while not finish.is_set():await asyncio.sleep(.005)
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(transport=httpx.MockTransport(upstream))) as c,ThreadPoolExecutor() as pool:
        pending=pool.submit(c.post,'/tbm/api/preview',headers={'X-TBM-Token':'old-token'})
        try:
            assert started.wait(2)
            assert c.post('/tbm/api/intake',headers={'X-TBM-Token':'new-token'}).text=='8041'
        finally:finish.set()
        assert pending.result(timeout=2).text=='8040'


@pytest.mark.parametrize('path',['/','/assessment/new','/assessment/draft','/tbm','/tbm-management','/assets/app.js','/assets/app.css'])
def test_opt_in_frontend_uses_same_worker_as_release(path):
    # Distinct workers reproduce a green release endpoint serving stale HTML.
    calls=[]
    def upstream(r):
        calls.append(r)
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8045',port=8046,
                    tbm_target='http://127.0.0.1:8047',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream)),base_url='https://team.ts.net') as c:
        assert c.get('/service-release').text=='8045'
        assert c.get(path+'?measurement=verification',headers={'Authorization':'Bearer test-session'}).text=='8045'
        assert calls[-1].url.query==b'measurement=verification'
        assert calls[-1].headers['host']=='team.ts.net'
        assert calls[-1].headers['authorization']=='Bearer test-session'
        assert c.post('/tbm/api/preview',json={'synthetic':True}).text=='8047'


def test_opt_in_frontend_preserves_old_tbm_token_routing():
    def upstream(r):
        if r.url.path=='/tbm/api/status':
            return httpx.Response(200,json={'database':'mysql','token':'legacy-'+str(r.url.port)})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8045',port=8046,
                    tbm_target='http://127.0.0.1:8047',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as c:
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'legacy-8040'}).text=='8040'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'legacy-8041'}).text=='8041'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'current'}).text=='8047'


def test_frontend_opt_in_does_not_bypass_gateway_access_or_follow_redirects():
    def upstream(r):
        return httpx.Response(403,stream=httpx.ByteStream(b'gateway-access-denied'))
    with TestClient(create_router(frontend_from_api=True,transport=httpx.MockTransport(upstream))) as c:
        assert c.get('/assessment/new').status_code==403
    with pytest.raises(ValueError):create_router(frontend_from_api='true')


@pytest.mark.parametrize('enabled',[False,True])
def test_supervisor_restart_retains_frontend_routing_choice(enabled):
    from scripts.team_continuity import router_arguments
    args=router_arguments({'router_port':8046,'frontend_from_api':enabled})
    assert ('--frontend-from-api' in args)==enabled
    assert args[args.index('--api-target')+1]=='http://127.0.0.1:8045'
    assert args[args.index('--tbm-target')+1]=='http://127.0.0.1:8047'
    assert '--frontend-from-api' not in router_arguments({})


def test_frontend_route_returns_redirect_without_contacting_external_host():
    calls=[]
    def upstream(r):
        calls.append(str(r.url))
        return httpx.Response(302,headers={'Location':'https://external.invalid/'},stream=httpx.ByteStream(b''))
    with TestClient(create_router(frontend_from_api=True,transport=httpx.MockTransport(upstream))) as c:
        assert c.get('/',follow_redirects=False).status_code==302
    assert calls==['http://127.0.0.1:8040/']


@pytest.mark.parametrize('path',['/api/v1/drafts','/api/v1/assessments','/tbm/api/preview','/tbm/api/documents'])
def test_partial_disconnected_upload_never_reaches_generation_or_storage(monkeypatch,path):
    from starlette.requests import Request, ClientDisconnect
    async def interrupted(self):
        yield b'{"secret-work":'
        raise ClientDisconnect()
    calls=[]
    def upstream(r):
        calls.append(r)
        pytest.fail('Truncated body must never reach a worker')
    monkeypatch.setattr(Request,'stream',interrupted)
    with TestClient(create_router(frontend_from_api=True,transport=httpx.MockTransport(upstream))) as c:
        reply=c.post(path,content=b'{}',headers={'Idempotency-Key':'keep-this-key'})
    assert reply.status_code==499
    assert reply.json()['error']['code']=='CLIENT_DISCONNECTED'
    assert 'secret-work' not in reply.text and not calls


@pytest.mark.parametrize('first_failure',['offline','invalid_json','invalid_token'])
def test_unavailable_first_legacy_worker_does_not_hide_second_token(first_failure):
    def upstream(r):
        if r.url.path=='/tbm/api/status':
            if r.url.port==8040:
                if first_failure=='offline':raise httpx.ConnectError('offline',request=r)
                if first_failure=='invalid_json':return httpx.Response(200,text='not json')
                return httpx.Response(200,json={'token':{'invalid':'shape'}})
            return httpx.Response(200,json={'database':'mysql','token':'second-worker-token'})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    with TestClient(create_router(api_target='http://127.0.0.1:8045',port=8046,
                    tbm_target='http://127.0.0.1:8047',frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as c:
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'second-worker-token'}).text=='8041'
        assert c.post('/tbm/api/preview',headers={'X-TBM-Token':'current-worker-token'}).text=='8047'
