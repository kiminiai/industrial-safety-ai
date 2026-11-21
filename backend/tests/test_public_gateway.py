import asyncio
import gzip
import json
import threading
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from fastapi.testclient import TestClient
from app.public_gateway import create_gateway,read_registry
from scripts.switch_public_release import switch

ORIGIN='https://desktop-dvrjegp.tailf0cb1c.ts.net:10000'
def registry(tmp_path):
    path=tmp_path/'releases.json'
    value={'origin':ORIGIN,'active':'a','legacy':'legacy','releases':{
        'legacy':{'url':'http://127.0.0.1:8090'},'a':{'url':'http://127.0.0.1:8091'},'b':{'url':'http://127.0.0.1:8092'}}}
    path.write_text(json.dumps(value));return path,value

def response(request):
    if request.url.path=='/health':return httpx.Response(200,json={'environment':'isolated-public-demo'})
    return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'port':request.url.port,'csrf':request.headers.get('x-demo-token')}).encode()),
        headers={'Content-Type':'application/json',**({'Set-Cookie':'safemate_judge=private-guest; Secure; HttpOnly; Path=/'} if request.url.path=='/demo/session' else {})})

def test_release_switch_keeps_sessions_and_inflight_requests(tmp_path):
    path,value=registry(tmp_path);started=threading.Event();finish=threading.Event()
    async def upstream(request):
        if request.url.path=='/api/slow':
            started.set()
            while not finish.is_set():await asyncio.sleep(.005)
        return response(request)
    app=create_gateway(path,httpx.MockTransport(upstream))
    with TestClient(app,base_url=ORIGIN) as client,ThreadPoolExecutor() as pool:
        entered=client.post('/demo/session');assert entered.json()['port']==8091
        assert client.cookies.get('safemate_release')=='a'
        pending=pool.submit(client.post,'/api/slow',headers={'Cookie':'safemate_release=a;safemate_judge=private-guest','X-Demo-Token':'csrf-preserved'})
        assert started.wait(2)
        value['active']='b';path.write_text(json.dumps(value))
        root=client.get('/')
        assert root.json()['port']==8092 and 'set-cookie' in root.headers
        assert client.post('/api/save',headers={'Cookie':'safemate_release=a;safemate_judge=private-guest'}).json()['port']==8091
        assert client.post('/demo/session',headers={'Cookie':''}).json()['port']==8092
        finish.set();result=pending.result(timeout=2)
        assert result.status_code==200 and result.json()=={'port':8091,'csrf':'csrf-preserved'}
        assert all(count==0 for count in app.state.inflight.values())

def test_pre_gateway_sessions_are_adopted_by_legacy_worker(tmp_path):
    path,_=registry(tmp_path)
    with TestClient(create_gateway(path,httpx.MockTransport(response)),base_url=ORIGIN) as client:
        result=client.post('/demo/session',headers={'Cookie':'safemate_judge=old-private-guest'})
        assert result.json()['port']==8090 and client.cookies.get('safemate_release')=='legacy'

def test_compressed_assets_retain_valid_bytes_and_headers(tmp_path):
    path,_=registry(tmp_path);text=b'const value=1;'*200;compressed=gzip.compress(text)
    def upstream(request):return httpx.Response(200,stream=httpx.ByteStream(compressed),headers={'Content-Encoding':'gzip','Content-Type':'text/javascript','Cache-Control':'public,max-age=31536000,immutable'})
    with TestClient(create_gateway(path,httpx.MockTransport(upstream)),base_url=ORIGIN) as client:
        result=client.get('/assets/test.js')
        assert result.content==text and result.headers['Content-Encoding']=='gzip'
        assert 'immutable' in result.headers['Cache-Control']

def test_unhealthy_release_cannot_be_selected(tmp_path,monkeypatch):
    path,_=registry(tmp_path)
    monkeypatch.setattr('scripts.switch_public_release.healthy',lambda url:False)
    with pytest.raises(ValueError,match='not healthy'):switch(path,'b')
    assert read_registry(path)['active']=='a'

def test_production_ports_are_never_valid_workers(tmp_path):
    path,value=registry(tmp_path);value['releases']['b']['url']='http://127.0.0.1:8040';path.write_text(json.dumps(value))
    with pytest.raises(ValueError):read_registry(path)


@pytest.mark.parametrize('method,path_name', [('GET','/'), ('GET','/assessment/new?token=do-not-forward'), ('POST','/demo/session')])
def test_real_entry_does_not_forward_private_requests_or_demo_cookies(tmp_path,method,path_name):
    path,value=registry(tmp_path)
    value['real_service_entry']='https://desktop-dvrjegp.tailf0cb1c.ts.net/'
    path.write_text(json.dumps(value))
    def no_upstream(request):
        pytest.fail('Entry redirect must not proxy demo or private data')
    with TestClient(create_gateway(path,httpx.MockTransport(no_upstream)),base_url=ORIGIN) as c:
        r=c.request(method,path_name,content=b'private-body',follow_redirects=False,
                    headers={'Cookie':'safemate_judge=stale;safemate_release=a'})
        assert r.status_code==303
        assert r.headers['location']==value['real_service_entry']
        assert r.headers['cache-control']=='no-store'
        assert r.headers['referrer-policy']=='no-referrer'
        assert len(r.headers.get_list('set-cookie'))==2


def test_real_entry_cannot_redirect_to_foreign_destination(tmp_path):
    path,value=registry(tmp_path)
    value['real_service_entry']='https://foreign.example/'
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError):read_registry(path)
