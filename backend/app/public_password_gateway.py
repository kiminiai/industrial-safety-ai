"""Public QR transport with real password authentication; no demo or identity bypass."""
import ipaddress
import asyncio
import json
import re
import secrets
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from starlette.requests import ClientDisconnect
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

ORIGIN = 'https://desktop-dvrjegp.tailf0cb1c.ts.net:10000'
COOKIE = '__Host-safemate_public_session'
SAFE_HEADERS = {'content-type', 'content-disposition', 'retry-after', 'x-next-after',
                'x-assessment-warning-count', 'x-assessment-review-url', 'x-assessment-template',
                'x-tbm-template', 'x-tbm-version', 'x-request-id'}


def create_public_gateway(*, api_origin, project_key, frontend, tbm_origin=None, transport=None, guest_sessions=None, legacy_tbm_origin=None):
    if legacy_tbm_origin is not None and (tbm_origin,legacy_tbm_origin) not in (('http://127.0.0.1:8072','http://127.0.0.1:8057'),('http://127.0.0.1:8084','http://127.0.0.1:8057'),('http://127.0.0.1:8086','http://127.0.0.1:8057')):
        raise ValueError('Reviewed TBM handover pair required')
    for endpoint in (api_origin, tbm_origin, legacy_tbm_origin):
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
        try:
            response = await call_next(request)
        except ClientDisconnect:
            response = JSONResponse({'error': {'code': 'CLIENT_DISCONNECTED', 'message': '연결이 끊겼습니다. 입력 내용을 유지하고 다시 시도해 주세요.'}}, status_code=499)
        except Exception as exc:
            request_id = secrets.token_hex(8)
            # No request body, account/token or company text in error logs.
            logging.getLogger(__name__).error('qr_failure id=%s method=%s category=%s', request_id, request.method, type(exc).__name__)
            response = JSONResponse({'error': {'code': 'QR_REQUEST_FAILED', 'message': '서버 응답을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.'}}, status_code=503, headers={'X-Request-ID': request_id})
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
            'Strict-Transport-Security': 'max-age=3600',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        return response

    @app.api_route('/{path:path}', methods=['GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS'])
    async def handle(path, request: Request):
        client = app.state.client
        if guest_sessions and path == 'public/bootstrap.js':
            html=(frontend/'index.html').read_text(encoding='utf-8')
            entry=re.search(r'<script[^>]+src="(/assets/[^"<>]+\.js)"[^>]*>',html)
            if not entry:return Response(status_code=503)
            script="""const r=await fetch('/public/session',{method:'POST',credentials:'same-origin'});
if(!r.ok)throw new Error('QR 연결을 다시 열어 주세요.');
const s=await r.json();sessionStorage.setItem('safemate-auth-token',s.access_token);
sessionStorage.setItem('safemate-auth-user-id',s.user.user_id);sessionStorage.setItem('userRole',s.user.role);
sessionStorage.setItem('userId',s.user.username);
if(location.pathname==='/')history.replaceState({},'', '/homepage');
await import(ENTRY);""".replace('ENTRY',json.dumps(entry[1]))
            return Response(script,media_type='application/javascript')
        if guest_sessions and path == 'public/session':
            if request.method!='POST':return Response(status_code=405)
            token=request.cookies.get(COOKIE)
            user=guest_sessions.user(token)
            if user:
                check=await client.get(api_origin+'/api/v1/auth/me',headers={'X-Project-Key':project_key,'Authorization':'Bearer '+token})
                if check.status_code!=200:user=None
            if not user:
                try:value=await asyncio.to_thread(guest_sessions.create)
                except RuntimeError:return Response('접속이 많습니다. 잠시 후 다시 열어 주세요.',status_code=429)
                token=value['access_token'];user=value['user']
            response=JSONResponse({'access_token':token,'user':user})
            response.set_cookie(COOKIE,token,max_age=28800,secure=True,httponly=True,samesite='strict',path='/')
            return response
        if path == 'gateway-health':
            try:
                r = await client.get(api_origin+'/api/v1/capabilities', headers={'X-Project-Key': project_key}, timeout=5)
                access = r.json().get('user_access', {})
                ready = r.status_code == 200 and access.get('workflow_enforced') and access.get('password_login_enabled') and access.get('password_login_required')
            except (httpx.HTTPError, ValueError): ready = False
            return JSONResponse({'status': 'ready' if ready else 'not_ready', 'mode': 'automatic-session-real-service' if guest_sessions else 'authenticated-real-service'}, status_code=200 if ready else 503)
        bootstrap = path in ('health', 'ready')
        is_api = path.startswith('api/v1/') or bootstrap
        is_tbm = path.startswith('tbm/api/')
        if not is_api and not is_tbm:
            if request.method not in ('GET','HEAD') or path.startswith(('api/', 'demo/', 'tbm/api')):
                return Response(status_code=404)
            candidate = (frontend/path).resolve()
            if not candidate.is_relative_to(frontend) or any(v.startswith('.') for v in path.split('/') if v):
                return Response(status_code=404)
            if guest_sessions and (not candidate.is_file() or candidate.name=='index.html') and not path.startswith('assets/'):
                html=(frontend/'index.html').read_text(encoding='utf-8')
                html=re.sub(r'<script[^>]+src="/assets/[^"<>]+\.js"[^>]*></script>', '<script type="module" src="/public/bootstrap.js"></script>',html,count=1)
                return Response(html,media_type='text/html')
            if candidate.is_file(): return FileResponse(candidate)
            if path.startswith('assets/'): return Response(status_code=404)
            return FileResponse(frontend/'index.html')
        login = path == 'api/v1/auth/login'
        token = request.headers.get('authorization')
        if token is None and request.cookies.get(COOKIE): token = 'Bearer '+request.cookies[COOKIE]
        headers = {'X-Project-Key': project_key}
        if token: headers['Authorization'] = token
        guest_token=token[7:] if token and token.startswith('Bearer ') else ''
        if guest_sessions and not bootstrap and path!='api/v1/capabilities':
            if not guest_sessions.user(guest_token) or not guest_sessions.permitted(guest_token,path,request.method):return denied(403)
        # Authentication always uses the actual bearer session, never browser proxy identities.
        # A known TBM token may select the old approved worker only after authentication.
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
            hint=request.headers.get('x-tbm-token','')
            previous_origins = (('http://127.0.0.1:8084','http://127.0.0.1:8072',legacy_tbm_origin) if tbm_origin=='http://127.0.0.1:8086' else ('http://127.0.0.1:8072',legacy_tbm_origin) if tbm_origin=='http://127.0.0.1:8084' else (legacy_tbm_origin,))
            # Current worker first: never probe every retired worker for a current token.
            async def status_token(origin):
                try:
                    r=await client.get(origin+'/tbm/api/status',headers={'Host':urlsplit(origin).netloc},timeout=3)
                    value=r.json().get('token') if r.status_code==200 else None
                    return value if isinstance(value,str) and value else None
                except (httpx.HTTPError,ValueError):return None
            tbm_token=await status_token(target)
            if hint and (not tbm_token or not secrets.compare_digest(tbm_token,hint)):
                for previous_origin in previous_origins:
                    if not previous_origin:continue
                    previous_token=await status_token(previous_origin)
                    if previous_token and secrets.compare_digest(previous_token,hint):
                        target=previous_origin;tbm_token=previous_token;break
            headers = {'Origin': target, 'Host': urlsplit(target).netloc}
            if not tbm_token: return Response(status_code=503)
            headers['X-TBM-Token'] = tbm_token
        for name in ('content-type','idempotency-key','last-event-id'):
            if name in request.headers: headers[name] = request.headers[name]
        body = bytearray()
        # Bodyless reads must not wait for a mobile connection's receive stream.
        # Never forward a truncated write as a complete save/generation request.
        if request.method not in ('GET', 'HEAD'):
            try:
                async for part in request.stream():
                    body.extend(part)
                    if len(body) > 1024*1024:
                        return JSONResponse({'error': {'code': 'REQUEST_TOO_LARGE', 'message': '입력 내용이 너무 큽니다.'}}, status_code=413)
            except ClientDisconnect:
                return JSONResponse({'error': {'code': 'CLIENT_DISCONNECTED', 'message': '전송 중 연결이 끊겼습니다. 입력 내용을 유지하고 다시 시도해 주세요.'}}, status_code=499)
        if guest_sessions:
            try:payload=json.loads(body) if body else None
            except ValueError:return JSONResponse({'error':{'code':'INVALID_JSON','message':'입력 형식을 확인해 주세요.'}},status_code=400)
            if not guest_sessions.permitted(guest_token,path,request.method,payload) and not bootstrap and path!='api/v1/capabilities':return denied(403)
            kinds={'api/v1/sites':'sites','api/v1/assessments':'assessments','tbm/api/documents':'tbm-documents'}
            if request.method=='GET' and path in kinds:
                rows=[]
                for identifier in guest_sessions.ids(guest_token,kinds[path]):
                    try:
                        r=await client.get(target+'/'+path+'/'+identifier,headers=headers)
                        if r.status_code == 404: continue
                        if r.status_code != 200: raise ValueError('list detail unavailable')
                        row=r.json()
                        if not isinstance(row,dict): raise ValueError('list detail format')
                    except (httpx.HTTPError,ValueError):
                        return JSONResponse({'error':{'code':'QR_LIST_UNAVAILABLE','message':'목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'}},status_code=503)
                    if r.status_code==200:
                        if is_tbm:row={'id':identifier,'version':row['version'],'title':row.get('input',{}).get('title',''),'created_at':row.get('created_at'),'last_saved_at':row.get('last_saved_at'),'archived_at':row.get('archived_at')}
                        rows.append(row)
                q=request.query_params.get('q','')
                if q:rows=[r for r in rows if any(q in str(r.get(k) or '') for k in ('title','name','site_name','author_name')) or any(q in str(t.get('name') or '') for t in r.get('tasks',[]) if isinstance(t,dict))]
                try:offset=max(0,int(request.query_params.get('offset',0)));limit=min(100,max(1,int(request.query_params.get('limit',20))))
                except ValueError:return JSONResponse({'error':{'code':'INVALID_PAGINATION','message':'조회 범위를 확인해 주세요.'}},status_code=422)
                total=len(rows);rows=rows[offset:offset+limit]
                return JSONResponse(rows if is_tbm else {'items':rows,'total':total,'limit':limit,'offset':offset},headers={'X-Total-Count':str(total),'X-Has-More':str(offset+len(rows)<total).lower()})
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
        from .tbm_preview_errors import preview_error_response
        friendly=preview_error_response(path,upstream.status_code,upstream.content)
        if friendly is not None:return friendly
        if path == 'api/v1/search/risk-candidates' and upstream.status_code == 200:
            from .qr_quality import equipment_guard
            try:
                value=equipment_guard(upstream.json(),json.loads(body).get('query',''))
                if value.get('no_results_reason')=='qr_equipment_evidence_not_found':
                    return JSONResponse({'error':{'code':'QR_EQUIPMENT_EVIDENCE_NOT_FOUND','message':'입력한 장비에 맞는 근거를 찾지 못했습니다. 작업·장비를 구체적으로 입력해 다시 검색해 주세요.'}},status_code=422)
                upstream=httpx.Response(upstream.status_code,json=value,headers={k:v for k,v in upstream.headers.items() if k.lower() in SAFE_HEADERS})
            except (ValueError,TypeError,AttributeError):
                return JSONResponse({'error':{'code':'QR_SEARCH_FORMAT','message':'검색 결과를 다시 확인해 주세요.'}},status_code=502)
        if upstream.content and ('application/json' in request.headers.get('accept','') or upstream.status_code >= 400) and 'application/json' not in upstream.headers.get('content-type',''):
            return JSONResponse({'error':{'code':'QR_UPSTREAM_FORMAT','message':'서버 연결을 확인하고 있습니다. 잠시 후 다시 시도해 주세요.'}},status_code=502)
        response = Response(upstream.content,status_code=upstream.status_code,
                            headers={k:v for k,v in upstream.headers.items() if k.lower() in SAFE_HEADERS})
        if guest_sessions and upstream.status_code<300 and 'application/json' in upstream.headers.get('content-type',''):
            guest_sessions.record(guest_token,upstream.json())
        if login and upstream.status_code == 200:
            value = upstream.json().get('access_token')
            if value: response.set_cookie(COOKIE,value,max_age=28800,secure=True,httponly=True,samesite='strict',path='/')
        if path == 'api/v1/auth/logout': response.delete_cookie(COOKIE,secure=True,httponly=True,samesite='strict',path='/')
        return response
    return app
