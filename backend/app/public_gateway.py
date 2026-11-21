"""Stable public entry; application releases change without stopping old requests."""
import asyncio
import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, RedirectResponse

PIN = 'safemate_release'
HOP = {'connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade','content-length'}


def read_registry(path):
    value = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if value.get('origin') != 'https://desktop-dvrjegp.tailf0cb1c.ts.net:10000' or any(value.get(key) not in value.get('releases',{}) for key in ('active','legacy')):
        raise ValueError('Explicit public origin and registered active/legacy workers required')
    if value['origin'] != 'https://desktop-dvrjegp.tailf0cb1c.ts.net:10000':
        raise ValueError('Unexpected public origin')
    releases = value['releases']
    if value.get('real_service_entry') not in (None, 'https://desktop-dvrjegp.tailf0cb1c.ts.net/'):
        raise ValueError('Only the existing authenticated service entry is permitted')
    if value['active'] not in releases or value['legacy'] not in releases or not 1 <= len(releases) <= 9:
        raise ValueError('Invalid release registry')
    for key, release in releases.items():
        url = urlsplit(release['url'])
        if (not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', key) or url.scheme != 'http' or url.hostname != '127.0.0.1'
                or url.port not in range(8090,8099) or url.path not in ('','/') or url.username or url.password or url.query or url.fragment):
            raise ValueError('Only isolated local release ports are allowed')
    return value


def create_gateway(registry, transport=None):
    registry = Path(registry)
    read_registry(registry)
    counts = {}
    last_seen = {}

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(timeout=460, trust_env=False, follow_redirects=False, transport=transport) as client:
            app.state.client = client
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.inflight = counts
    app.state.last_seen = last_seen

    @app.get('/gateway-health')
    async def health(request: Request):
        config = read_registry(registry)
        if request.headers.get('host') not in ('127.0.0.1:8099','127.0.0.1:8100', urlsplit(config['origin']).netloc):
            return Response(status_code=403)
        try:
            result = await app.state.client.get(config['releases'][config['active']]['url']+'/health',headers={'Host':urlsplit(config['origin']).netloc}, timeout=4)
            ready = result.status_code == 200 and result.json().get('environment') == 'isolated-public-demo'
        except (httpx.HTTPError, ValueError):
            ready = False
        return JSONResponse({'status':'ready' if ready else 'not_ready','environment':'public-release-gateway'},status_code=200 if ready else 503)

    @app.api_route('/{path:path}',methods=['GET','POST','PUT','HEAD','OPTIONS','DELETE'])
    async def proxy(path: str, request: Request):
        config = read_registry(registry)
        if request.headers.get('host') not in ('127.0.0.1:8099','127.0.0.1:8100',urlsplit(config['origin']).netloc):
            return JSONResponse({'error':{'message':'Unknown public host'}},status_code=403)
        if config.get('real_service_entry'):
            # QR enters the real authenticated service; no corporate API or
            # credentials are proxied to an anonymous public session. Never
            # forward old demo request bodies, cookies, queries, or deep links.
            response = RedirectResponse(config['real_service_entry'], status_code=303)
            response.headers.update({'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer'})
            response.delete_cookie('safemate_judge', secure=True, httponly=True, samesite='lax')
            response.delete_cookie(PIN, secure=True, httponly=True, samesite='lax')
            return response
        pin = request.cookies.get(PIN)
        # Existing guest cookies must keep reaching the worker that owns them.
        fresh_entry = request.method=='GET' and path=='' and pin!=config['active']
        release_id = config['active'] if fresh_entry else pin if pin in config['releases'] else config['legacy'] if request.cookies.get('safemate_judge') else config['active']
        target = config['releases'][release_id]['url']+'/'+path
        if request.url.query:
            target += '?'+request.url.query
        parts = []
        size = 0
        async for part in request.stream():
            size += len(part)
            if size > 50000:
                return JSONResponse({'error':{'message':'요청이 너무 큽니다.'}},status_code=413)
            parts.append(part)
        headers = {k:v for k,v in request.headers.items() if k.lower() not in HOP|{'host'}}
        headers['host'] = urlsplit(config['origin']).netloc
        counts[release_id] = counts.get(release_id,0)+1
        last_seen[release_id] = time.time()
        try:
            async with app.state.client.stream(request.method,target,headers=headers,content=b''.join(parts)) as reply:
                content = b''.join([chunk async for chunk in reply.aiter_raw()])
            response = Response(content,status_code=reply.status_code)
            response.raw_headers = [(k.encode('latin-1'),v.encode('latin-1')) for k,v in reply.headers.multi_items()
                if k.lower() not in HOP]
            response.headers['Content-Length'] = str(len(content))
            if fresh_entry:
                response.delete_cookie('safemate_judge',secure=True,httponly=True,samesite='lax')
                response.delete_cookie(PIN,secure=True,httponly=True,samesite='lax')
            if path == 'demo/session' and reply.status_code == 200:
                response.set_cookie(PIN,release_id,max_age=4*3600,secure=True,httponly=True,samesite='lax')
            return response
        except httpx.HTTPError:
            return JSONResponse({'error':{'code':'RELEASE_UNAVAILABLE','message':'체험 서버 연결을 확인하고 있습니다. 입력과 선택을 유지한 채 잠시 후 다시 시도해 주세요.'}},status_code=503)
        finally:
            counts[release_id] -= 1
            last_seen[release_id] = time.time()

    return app
