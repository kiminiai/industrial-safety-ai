"""Tailnet-only production UI and API gateway. Bind exclusively to loopback behind Serve."""
from contextlib import asynccontextmanager
from dataclasses import dataclass
import ipaddress
import hashlib
import json
import logging
from time import perf_counter
from uuid import uuid4
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.requests import ClientDisconnect
from .release import running_commit

logger = logging.getLogger("safemate.team_gateway")

MAX_REQUEST = 1024 * 1024
MAX_RESPONSE = 32 * 1024 * 1024
RESPONSE_HEADERS = {'content-type','content-disposition','x-request-id','retry-after',
                    'x-next-after','x-measurement','x-time-basis',
                    'x-assessment-warning-count','x-assessment-review-url','x-assessment-template','x-tbm-template','x-tbm-version'}


def frontend_build_id(dist):
    """Fingerprint served bytes, not the possibly newer frontend source checkout."""
    entries=[]
    total=0
    for path in sorted(dist.rglob('*')):
        if path.is_symlink():
            raise ValueError('Release files must not be symlinks')
        if not path.is_file():
            continue
        if len(entries)>=5000 or not path.resolve().is_relative_to(dist):
            raise ValueError('Invalid release directory')
        with path.open('rb') as stream:
            data=stream.read(MAX_RESPONSE+1)
        total+=len(data)
        if total>MAX_RESPONSE:
            raise ValueError('Release exceeds the diagnostic size limit')
        entries.append((path.relative_to(dist).as_posix(),hashlib.sha256(data).hexdigest()))
    if not any(name=='index.html' for name,_ in entries):
        raise ValueError('Release entrypoint is missing')
    return hashlib.sha256(json.dumps(entries,separators=(',',':')).encode()).hexdigest()


@dataclass
class GatewaySettings:
    public_origin: str
    api_origin: str
    project_key: str
    allowed_logins: list[str]
    dist: Path
    identity_secret: str|None = None

    def __post_init__(self):
        public, api = urlsplit(self.public_origin), urlsplit(self.api_origin)
        if (public.scheme != 'https' or not (public.hostname or '').endswith('.ts.net')
                or public.port not in (None, 443) or public.username or public.password
                or public.path or public.query or public.fragment):
            raise ValueError('Use the exact HTTPS Tailscale origin, without a path.')
        if (api.scheme != 'http' or api.hostname != '127.0.0.1' or not api.port
                or api.username or api.password or api.path or api.query or api.fragment):
            raise ValueError('The upstream API must be an explicit loopback HTTP origin.')
        if (not isinstance(self.project_key, str) or len(self.project_key) < 32
                or any(not 33 <= ord(c) <= 126 for c in self.project_key)):
            raise ValueError('A private project key is required.')
        if (not isinstance(self.allowed_logins, list) or not self.allowed_logins
                or any(not isinstance(v, str) or not v.strip() or any(c in v for c in '\r\n') for v in self.allowed_logins)):
            raise ValueError('Explicit Tailscale user logins are required.')
        self.allowed_logins = {v.casefold() for v in self.allowed_logins}
        if self.identity_secret is not None and len(self.identity_secret)<32:
            raise ValueError('Use a private gateway identity secret')
        self.dist = Path(self.dist).resolve()
        if not (self.dist / 'index.html').is_file():
            raise ValueError('Build the production frontend first.')


def make_gateway(cfg: GatewaySettings, *, transport=None):
    startup_ui_build=frontend_build_id(cfg.dist)
    gateway_commit=running_commit()
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url=cfg.api_origin, trust_env=False, follow_redirects=False,
                                     timeout=190, transport=transport) as client:
            app.state.upstream = client
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware('http')
    async def protect(request: Request, call_next):
        def denied(code=403):
            return JSONResponse({'error': {'code':'TEAM_ACCESS_DENIED','message':'허용된 팀 기기에서 접속하세요.'}},
                                status_code=code,headers={'Cache-Control':'no-store'})
        try:
            local = ipaddress.ip_address(request.client.host).is_loopback
        except (AttributeError, ValueError):
            local = False
        if not local:
            return denied()
        if request.headers.get('host','').casefold() != urlsplit(cfg.public_origin).netloc.casefold():
            return denied()
        login = request.headers.get('tailscale-user-login','').casefold()
        if login not in cfg.allowed_logins:
            return denied()
        origin = request.headers.get('origin')
        mutation = request.method not in ('GET','HEAD','OPTIONS')
        if (origin is not None and origin != cfg.public_origin) or (mutation and origin != cfg.public_origin):
            return denied()
        if request.url.path.startswith('/api/') and request.headers.get('sec-fetch-site') == 'cross-site':
            return denied()
        response = await call_next(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
            'X-UI-Build':startup_ui_build,
            'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
            'Strict-Transport-Security':'max-age=3600',
            'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        return response

    @app.middleware('http')
    async def trace(request: Request, call_next):
        # Server-generated identity: never log user-provided IDs, URLs or payloads.
        request.state.team_request_id = uuid4().hex
        started = perf_counter()
        response = await call_next(request)
        response.headers['X-Team-Request-ID'] = request.state.team_request_id
        route = request.scope.get('route')
        route_name = getattr(route, 'name', 'access_denied')
        record = {'event':'team_request','request_id':request.state.team_request_id,
                  'method':request.method,'route':route_name,'status':response.status_code,
                  'duration_ms':round((perf_counter()-started)*1000)}
        logger.info(json.dumps(record,separators=(',',':')))
        return response

    @app.get('/service-release')
    async def service_release():
        try:
            current_ui_build=frontend_build_id(cfg.dist)
        except (OSError,ValueError):
            current_ui_build=None
        backend_commit=None
        try:
            reply=await app.state.upstream.get('/api/v1/capabilities',
                headers={'X-Project-Key':cfg.project_key},timeout=5)
            if reply.status_code==200:
                value=reply.json().get('backend_commit')
                if isinstance(value,str) and len(value) in (40,64) and all(c in '0123456789abcdef' for c in value):
                    backend_commit=value
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):
            pass
        unchanged=current_ui_build==startup_ui_build
        ready=unchanged and backend_commit is not None
        return JSONResponse({'ready':ready,'gateway_commit':gateway_commit,
            'running_backend_commit':backend_commit,'frontend_build_id':startup_ui_build,
            'current_frontend_build_id':current_ui_build,
            'frontend_matches_startup':unchanged,'frontend_source_commit_inferred':False,
            'browser_cache_checked':False,'model_inference_tested':False,
            'database_writes_requested':False},status_code=200 if ready else 503)

    @app.api_route('/api/v1/{path:path}', methods=['GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS'])
    @app.api_route('/ready', methods=['GET','HEAD'])
    @app.api_route('/health', methods=['GET','HEAD'])
    async def proxy(request: Request, path: str = ''):
        chunks, size = [], 0
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_REQUEST:
                    return JSONResponse({'error':{'code':'REQUEST_TOO_LARGE'}},status_code=413)
                chunks.append(chunk)
        except ClientDisconnect:
            # No complete body exists: never forward a partial mutation upstream.
            return JSONResponse({'error':{'code':'CLIENT_DISCONNECTED',
                'message':'요청 전송 중 연결이 종료됐습니다. 입력과 요청 키를 유지하세요.'}},status_code=499)
        headers = {'X-Project-Key':cfg.project_key}
        for name in ('content-type','idempotency-key','authorization','last-event-id'):
            if name in request.headers: headers[name] = request.headers[name]
        if cfg.identity_secret:
            from .team_identity import assertion
            headers.update(assertion(request.headers['tailscale-user-login'],cfg.identity_secret))
        target = request.url.path
        if request.url.query: target += '?' + request.url.query
        try:
            if request.method=='GET' and request.url.path=='/api/v1/notifications/events':
                upstream=await app.state.upstream.send(app.state.upstream.build_request(
                    'GET',cfg.api_origin+target,headers=headers),stream=True)
                if upstream.status_code==200 and upstream.headers.get('content-type','').startswith('text/event-stream'):
                    async def events_body():
                        total=0
                        try:
                            async for part in upstream.aiter_bytes():
                                total+=len(part)
                                if total>MAX_RESPONSE:return
                                yield part
                        finally:await upstream.aclose()
                    return StreamingResponse(events_body(),media_type='text/event-stream',headers={'X-Accel-Buffering':'no'})
                try:
                    pieces=[];size=0
                    async for part in upstream.aiter_bytes():
                        size+=len(part)
                        if size>MAX_RESPONSE:return JSONResponse({'error':{'code':'UPSTREAM_RESPONSE_TOO_LARGE'}},status_code=502)
                        pieces.append(part)
                    return Response(b''.join(pieces),status_code=upstream.status_code,
                        headers={k:v for k,v in upstream.headers.items() if k.lower() in RESPONSE_HEADERS})
                finally:await upstream.aclose()
            # A full URL prevents a //path request from changing the upstream host.
            async with app.state.upstream.stream(request.method, cfg.api_origin + target,
                    headers=headers, content=b''.join(chunks)) as upstream:
                parts, total = [], 0
                async for part in upstream.aiter_bytes():
                    total += len(part)
                    if total > MAX_RESPONSE:
                        return JSONResponse({'error':{'code':'UPSTREAM_RESPONSE_TOO_LARGE'}},status_code=502)
                    parts.append(part)
                return Response(b''.join(parts),status_code=upstream.status_code,
                    headers={k:v for k,v in upstream.headers.items() if k.lower() in RESPONSE_HEADERS})
        except httpx.HTTPError:
            return JSONResponse({'error':{'code':'UPSTREAM_UNAVAILABLE','message':'개발 서버 준비 상태를 확인하세요.'}},status_code=502)

    @app.api_route('/{asset:path}', methods=['GET','HEAD'])
    async def frontend(asset: str):
        if asset.startswith('api/') or any(v.startswith('.') for v in asset.split('/') if v):
            return Response(status_code=404)
        candidate = (cfg.dist / asset).resolve()
        if not candidate.is_relative_to(cfg.dist):
            return Response(status_code=404)
        if candidate.is_file():
            return FileResponse(candidate)
        if asset.startswith('assets/'):
            return Response(status_code=404)
        return FileResponse(cfg.dist / 'index.html')

    return app


def create_app():
    path = Path(os.environ['TEAM_SERVER_CONFIG']).resolve()
    config = json.loads(path.read_text(encoding='utf-8'))
    private = json.loads((path.parent/'private-config.json').read_text(encoding='utf-8'))
    return make_gateway(GatewaySettings(public_origin=config['public_origin'], api_origin=config['api_origin'],
        project_key=private['api_key'], allowed_logins=config['allowed_logins'], dist=Path(config['frontend_dist']),
        identity_secret=private.get('team_identity_secret') if config.get('team_identity_enabled') else None))
