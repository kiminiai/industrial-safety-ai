"""Public QR transport with real password authentication; no demo or identity bypass."""
import ipaddress
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

ORIGIN = 'https://desktop-dvrjegp.tailf0cb1c.ts.net:10000'
COOKIE = '__Host-safemate_public_session'
SAFE_HEADERS = {'content-type', 'content-disposition', 'retry-after', 'x-next-after',
                'x-assessment-warning-count', 'x-assessment-review-url', 'x-assessment-template',
                'x-tbm-template', 'x-tbm-version', 'x-request-id'}


def create_public_gateway(*, api_origin, project_key, frontend, tbm_origin=None, transport=None):
    for endpoint in (api_origin, tbm_origin):
        if endpoint is None: continue
        p = urlsplit(endpoint)
        if p.scheme != 'http' or p.hostname != '127.0.0.1' or not p.port or p.path or p.query or p.fragment or p.username:
            raise ValueError('Explicit loopback upstream required')
    frontend = Path(frontend).resolve(strict=True)
    if not (frontend/'index.html').is_file() or not project_key:
        raise ValueError('Existing UI and private project key required')

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=460, transport=transport) as client:
            app.state.client = client
            yield
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def denied(code=401):
        return JSONResponse({'error': {'code': 'PUBLIC_LOGIN_REQUIRED', 'message': '로그인 후 이용해 주세요.'}}, status_code=code)

    @app.middleware('http')
    async def boundary(request, call_next):
        try: local = ipaddress.ip_address(request.client.host).is_loopback
        except (ValueError, AttributeError): local = False
        if not local or request.headers.get('host') != urlsplit(ORIGIN).netloc:
            return denied(403)
        origin = request.headers.get('origin')
        if (origin is not None and origin != ORIGIN) or (request.method not in ('GET','HEAD','OPTIONS') and origin != ORIGIN):
            return denied(403)
        if request.headers.get('sec-fetch-site') == 'cross-site' and request.url.path.startswith(('/api/', '/tbm/api/')):
            return denied(403)
        response = await call_next(request)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
            'Strict-Transport-Security': 'max-age=3600',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        return response

    @app.api_route('/{path:path}', methods=['GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS'])
    async def handle(path, request: Request):
        client = app.state.client
        if path == 'gateway-health':
            try:
                r = await client.get(api_origin+'/api/v1/capabilities', headers={'X-Project-Key': project_key}, timeout=5)
                access = r.json().get('user_access', {})
                ready = r.status_code == 200 and access.get('workflow_enforced') and access.get('password_login_enabled') and access.get('password_login_required')
            except (httpx.HTTPError, ValueError): ready = False
            return JSONResponse({'status': 'ready' if ready else 'not_ready', 'mode': 'authenticated-real-service'}, status_code=200 if ready else 503)
        bootstrap = path in ('health', 'ready')
        is_api = path.startswith('api/v1/') or bootstrap
        is_tbm = path.startswith('tbm/api/')
        if not is_api and not is_tbm:
            if request.method not in ('GET','HEAD') or path.startswith(('api/', 'demo/', 'tbm/api')):
                return Response(status_code=404)
            candidate = (frontend/path).resolve()
            if not candidate.is_relative_to(frontend) or any(v.startswith('.') for v in path.split('/') if v):
                return Response(status_code=404)
            if candidate.is_file(): return FileResponse(candidate)
            if path.startswith('assets/'): return Response(status_code=404)
            return FileResponse(frontend/'index.html')
        login = path == 'api/v1/auth/login'
        token = request.headers.get('authorization')
        if token is None and request.cookies.get(COOKIE): token = 'Bearer '+request.cookies[COOKIE]
        headers = {'X-Project-Key': project_key}
        if token: headers['Authorization'] = token
        # Never trust browser-provided project keys, proxy identities or TBM tokens.
        if not login and not bootstrap and path != 'api/v1/capabilities':
            try: actor = await client.get(api_origin+'/api/v1/auth/me', headers=headers, timeout=10)
            except httpx.HTTPError: return Response(status_code=503)
            if actor.status_code != 200: return denied()
        target = api_origin
        if is_tbm:
            if not tbm_origin: return Response(status_code=503)
            # The public gateway already checked the actual bearer session above.
            # TBM's loopback-only interface is the internal transport, not a user identity.
            target = tbm_origin
            headers = {'Origin': tbm_origin, 'Host': urlsplit(tbm_origin).netloc}
            try:
                status = await client.get(tbm_origin+'/tbm/api/status', headers={'Host': urlsplit(tbm_origin).netloc}, timeout=10)
                tbm_token = status.json().get('token') if status.status_code == 200 else None
            except (httpx.HTTPError, ValueError): tbm_token = None
            if not tbm_token: return Response(status_code=503)
            headers['X-TBM-Token'] = tbm_token
        for name in ('content-type','idempotency-key','last-event-id'):
            if name in request.headers: headers[name] = request.headers[name]
        body = bytearray()
        async for part in request.stream():
            body.extend(part)
            if len(body) > 1024*1024: return Response(status_code=413)
        url = target+'/'+path+('?' + request.url.query if request.url.query else '')
        try:
            if path == 'api/v1/notifications/events':
                upstream = await client.send(client.build_request(request.method,url,headers=headers),stream=True)
                async def stream():
                    try:
                        async for part in upstream.aiter_bytes(): yield part
                    finally: await upstream.aclose()
                return StreamingResponse(stream(),status_code=upstream.status_code,media_type=upstream.headers.get('content-type'))
            upstream = await client.request(request.method,url,headers=headers,content=bytes(body))
        except httpx.HTTPError:
            return JSONResponse({'error': {'code': 'UPSTREAM_UNAVAILABLE', 'message': '서버 연결을 확인해 주세요.'}},status_code=503)
        # Do not let upstream redirect the browser back into a private tailnet URL.
        if 300 <= upstream.status_code < 400: return Response(status_code=502)
        response = Response(upstream.content,status_code=upstream.status_code,
                            headers={k:v for k,v in upstream.headers.items() if k.lower() in SAFE_HEADERS})
        if login and upstream.status_code == 200:
            value = upstream.json().get('access_token')
            if value: response.set_cookie(COOKIE,value,max_age=28800,secure=True,httponly=True,samesite='strict',path='/')
        if path == 'api/v1/auth/logout': response.delete_cookie(COOKIE,secure=True,httponly=True,samesite='strict',path='/')
        return response
    return app
