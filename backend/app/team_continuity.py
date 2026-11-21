"""Private team handover. Existing API and TBM requests are never restarted."""
from contextlib import asynccontextmanager
import secrets
import httpx
import anyio
from fastapi import FastAPI,Request
from starlette.requests import ClientDisconnect
from fastapi.responses import Response,JSONResponse,StreamingResponse
from .tbm_preview_errors import preview_error_response


class _ClosingEventResponse(StreamingResponse):
    def __init__(self, upstream):
        self.upstream = upstream
        headers = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP}
        headers['X-Accel-Buffering'] = 'no'
        super().__init__(upstream.aiter_raw(), status_code=upstream.status_code, headers=headers)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.upstream.aclose()

HOP={'host','connection','transfer-encoding','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','upgrade','content-length'}

def create_router(old='http://127.0.0.1:8040',new='http://127.0.0.1:8041',transport=None,*,api_target=None,port=8042,tbm_target=None,frontend_from_api=False):
    if old!='http://127.0.0.1:8040' or new!='http://127.0.0.1:8041':raise ValueError('Private team workers only')
    api_target = api_target or old
    if api_target not in (old, 'http://127.0.0.1:8043','http://127.0.0.1:8045','http://127.0.0.1:8056','http://127.0.0.1:8058','http://127.0.0.1:8060','http://127.0.0.1:8064','http://127.0.0.1:8066','http://127.0.0.1:8068','http://127.0.0.1:8070','http://127.0.0.1:8080','http://127.0.0.1:8082','http://127.0.0.1:8088') or port not in (8042,8044,8046,8050,8051,8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087):
        raise ValueError('Reviewed private rollout workers only')
    if tbm_target not in (None,'http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049','http://127.0.0.1:8057','http://127.0.0.1:8072','http://127.0.0.1:8084','http://127.0.0.1:8086'):
        raise ValueError('Reviewed private TBM tracing worker only')
    if port in (8050,8051) or tbm_target=='http://127.0.0.1:8049':
        if port not in (8050,8051) or (api_target,tbm_target,frontend_from_api)!=('http://127.0.0.1:8043','http://127.0.0.1:8049',True):
            raise ValueError('Source-link rollout must preserve the existing API/frontend gateway')
    if port in (8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087) or api_target in ('http://127.0.0.1:8056','http://127.0.0.1:8058','http://127.0.0.1:8060','http://127.0.0.1:8064','http://127.0.0.1:8066','http://127.0.0.1:8068','http://127.0.0.1:8070','http://127.0.0.1:8080','http://127.0.0.1:8082','http://127.0.0.1:8088') or tbm_target in ('http://127.0.0.1:8057','http://127.0.0.1:8072','http://127.0.0.1:8084','http://127.0.0.1:8086'):
        if (port,api_target,tbm_target,frontend_from_api) not in ((8055,'http://127.0.0.1:8056','http://127.0.0.1:8057',True),(8059,'http://127.0.0.1:8058','http://127.0.0.1:8057',True),(8061,'http://127.0.0.1:8060','http://127.0.0.1:8057',True),(8065,'http://127.0.0.1:8064','http://127.0.0.1:8057',True),(8067,'http://127.0.0.1:8066','http://127.0.0.1:8057',True),(8069,'http://127.0.0.1:8068','http://127.0.0.1:8057',True),(8071,'http://127.0.0.1:8070','http://127.0.0.1:8057',True),(8073,'http://127.0.0.1:8070','http://127.0.0.1:8072',True),(8081,'http://127.0.0.1:8080','http://127.0.0.1:8072',True),(8083,'http://127.0.0.1:8082','http://127.0.0.1:8072',True),(8085,'http://127.0.0.1:8082','http://127.0.0.1:8084',True),(8087,'http://127.0.0.1:8088','http://127.0.0.1:8086',True)):
            raise ValueError('Reviewed November 21 release pair required')
    if not isinstance(frontend_from_api,bool):
        raise ValueError('Frontend routing must be an explicit boolean')
    frontend_target=api_target if frontend_from_api else new
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(trust_env=False,timeout=460,transport=transport,follow_redirects=False) as client:
            app.state.client=client
            yield
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    @app.get('/team-continuity-health')
    async def health(request:Request):
        if request.headers.get('host')!=f'127.0.0.1:{port}':return Response(status_code=404)
        for url in ((old,new,tbm_target) if tbm_target else (old,new)):
            try:
                reply=await app.state.client.get(url+'/tbm/api/status',timeout=5)
                if reply.status_code!=200 or reply.json().get('database')!='mysql':raise ValueError('not ready')
            except (httpx.HTTPError,ValueError):return JSONResponse({'status':'not_ready'},status_code=503)
        return {'status':'ready','environment':'private-team-continuity'}
    @app.api_route('/{path:path}',methods=['GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS'])
    async def proxy(path:str,request:Request):
        # Keep identity, origin and password authentication enforcement in the
        # existing workers; do not forge a Tailscale identity or project key.
        target=api_target if path.startswith('api/') or path in ('ready','health','service-release') else frontend_target
        if path.startswith('tbm/api/'):
            target=tbm_target or new
            token=request.headers.get('x-tbm-token','')
            if token:
                previous_workers=((old,new,'http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049','http://127.0.0.1:8057','http://127.0.0.1:8072','http://127.0.0.1:8084')
                    if tbm_target=='http://127.0.0.1:8086' else
                    (old,new,'http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049','http://127.0.0.1:8057','http://127.0.0.1:8072')
                    if tbm_target=='http://127.0.0.1:8084' else
                    (old,new,'http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049','http://127.0.0.1:8057')
                    if tbm_target=='http://127.0.0.1:8072' else
                    (old,new,'http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049')
                    if tbm_target=='http://127.0.0.1:8057' else
                    (old,new,'http://127.0.0.1:8047','http://127.0.0.1:8048')
                    if tbm_target=='http://127.0.0.1:8049' else
                    (old,new,'http://127.0.0.1:8047') if tbm_target=='http://127.0.0.1:8048' else
                    (old,new) if tbm_target else (old,))
                for previous_worker in previous_workers:
                    try:
                        status=await app.state.client.get(previous_worker+'/tbm/api/status',timeout=5)
                        payload=status.json() if status.status_code==200 else {}
                        previous=payload.get('token','') if isinstance(payload,dict) else ''
                        if isinstance(previous,str) and previous and secrets.compare_digest(token,previous):
                            target=previous_worker
                            break
                    except (httpx.HTTPError,ValueError):
                        # A failed legacy worker must not hide another live worker.
                        continue
        size=0;parts=[]
        try:
            async for part in request.stream():
                size+=len(part)
                if size>1024*1024:return JSONResponse({'error':{'message':'요청이 너무 큽니다.'}},status_code=413)
                parts.append(part)
        except ClientDisconnect:
            # Do not turn a truncated upload into an upstream generation/save.
            return JSONResponse({'error':{'code':'CLIENT_DISCONNECTED',
                'message':'요청 전송 중 연결이 종료됐습니다. 입력과 요청 키를 유지하세요.'}},status_code=499)
        headers={k:v for k,v in request.headers.items() if k.lower() not in HOP}
        headers['Host']=request.headers.get('host','')
        url=target+'/'+path+('?'+request.url.query if request.url.query else '')
        try:
            if request.method == 'GET' and path == 'api/v1/notifications/events':
                reply = await app.state.client.send(
                    app.state.client.build_request(request.method, url, headers=headers), stream=True)
                if reply.status_code == 200 and reply.headers.get('content-type','').split(';')[0].strip().lower() == 'text/event-stream':
                    return _ClosingEventResponse(reply)
                try:
                    content = await reply.aread()
                finally:
                    await reply.aclose()
                return Response(content, status_code=reply.status_code,
                    headers={k:v for k,v in reply.headers.items() if k.lower() not in HOP})
            async with app.state.client.stream(request.method,url,headers=headers,content=b''.join(parts)) as reply:
                content=b''.join([part async for part in reply.aiter_raw()])
            friendly=preview_error_response(path,reply.status_code,content)
            if friendly is not None:return friendly
            response=Response(content,status_code=reply.status_code)
            response.raw_headers=[(k.encode('latin-1'),v.encode('latin-1')) for k,v in reply.headers.multi_items() if k.lower() not in HOP]
            response.headers['Content-Length']=str(len(content))
            return response
        except httpx.HTTPError:
            return JSONResponse({'error':{'code':'TEAM_UPSTREAM_UNAVAILABLE','message':'연결 서버를 확인하고 있습니다. 입력은 유지됩니다.'}},status_code=503)
    return app
