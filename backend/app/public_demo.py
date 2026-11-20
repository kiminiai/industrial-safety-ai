"""Separate public judge experience. Never connects to the team's databases or gateway."""
import asyncio
import hashlib
import gzip
import logging
from functools import lru_cache
import json
import os
import re
import secrets
import time
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import select

from .db import Database
from .ingest import HEADERS, ingest
from .main import create_app as core_app
from .providers import LocalChatProvider
from .repository import Repository
from . import tables

COOKIE = 'safemate_judge'
TTL = 4 * 3600
ASSETS = Path(__file__).parent / 'public_demo_assets'
CASES = [
    ('지게차 화물 운반', '보행자와 지게차가 같은 통로에서 이동하며 접촉할 위험', '보행자와 운반 경로 분리 및 작업 전 주변 확인'),
    ('지게차 화물 적재', '높게 쌓이거나 한쪽으로 치우친 화물이 떨어질 위험', '적재 균형과 운전자 시야 확보 여부 확인'),
    ('박스 수작업 하역', '차량 적재함에서 무리한 자세로 박스를 내려 허리에 부담이 생길 위험', '중량과 작업 자세 확인 및 운반 보조도구 검토'),
    ('핸드파레트 운반', '젖은 바닥에서 미끄러지거나 화물과 함께 이동 중 충돌할 위험', '통로와 바닥 상태 확인 및 적재 안정성 점검'),
    ('롤테이너 이동', '기울어진 적재물이나 이동 중 롤테이너가 넘어질 위험', '화물 균형과 바퀴 상태 및 이동 경로 확인'),
    ('선반 물품 정리', '선반 위 물품이 작업자에게 떨어질 위험', '적재 상태 확인 및 작업구역 접근 관리'),
]


def seed(db):
    rows = [dict(zip(HEADERS, [f'DEMO-{i+1:03}', work, hazard, '교육용 가상 사례',
        None, measure, None, None])) for i, (work, hazard, measure) in enumerate(CASES)]
    payload = json.dumps(rows, ensure_ascii=False).encode()
    ingest(db, {'source_name': '심사위원 체험용 가상 사례 — 기업 원본 아님', 'sheet_name': '체험',
        'sha256': hashlib.sha256(payload).hexdigest(), 'headers': HEADERS, 'records': rows})


class DemoSearch:
    """Transparent sample keyword retrieval, not the production E5 evaluation corpus."""
    def __init__(self, repo):
        with repo.db.session() as c:
            self.rows = [dict(r) for r in c.execute(select(tables.document_chunks.c.chunk_id, tables.document_chunks.c.text))]
    def search(self, query, limit):
        terms = set(re.findall(r'[가-힣A-Za-z0-9]{2,}', query))
        terms.update(word for word in ('지게차','운반','적재','하역','박스','핸드파레트','롤테이너','선반','물품') if word in query)
        ranked = sorted((r for r in self.rows if any(t in r['text'] for t in terms)),
            key=lambda r: -sum(t in r['text'] for t in terms))
        return [{'chunk_id': r['chunk_id']} for r in ranked[:limit]]


@dataclass
class Guest:
    folder: Path
    token: str
    csrf: str
    created: float
    core: object
    tbm: object
    tbm_token: str
    db: object
    stack: object
    calls: int = 0
    generations: int = 0
    lock: object = field(default_factory=asyncio.Lock)


def create_demo(*, root, origin, tbm_factory=None, draft_provider=None, clock=time.time, max_sessions=30, frontend_dir=None, prewarm=False):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    frontend = Path(frontend_dir).resolve(strict=True) if frontend_dir else ASSETS
    if not (frontend/'index.html').is_file():
        raise ValueError('Built SafeMate frontend index required')
    parsed = urlsplit(origin)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError('Explicit credential-free HTTPS demo origin required')
    # Refuse inherited production identity/database setup; configure only the separate launcher.
    if any(os.environ.get(k, '0') != '0' for k in ('AUTH_API_ENABLED', 'TEAM_IDENTITY_ENABLED', 'TBM_PREPARATION_ENABLED')):
        raise ValueError('Use the isolated demo launcher, never the production environment')
    sessions = {}
    creation_lock = asyncio.Lock()
    generation_lock = asyncio.Lock()

    async def release(guest):
        await guest.stack.aclose()
        guest.db.close()
        engine = getattr(guest.tbm.state, 'engine', None)
        if engine is not None:
            engine.dispose()

    warm = []
    async def prepare_guest():
        folder = root / secrets.token_hex(16)
        folder.mkdir()
        db = Database.for_test(folder/'assessment.sqlite')
        db.initialize()
        seed(db)
        repo = Repository(db)
        token = secrets.token_urlsafe(40)
        core = core_app(database=db, api_key=token, search_provider=DemoSearch(repo),
            draft_provider=draft_provider, model_timeout_seconds=180, enforce_user_auth=False)
        stack = AsyncExitStack()
        await stack.enter_async_context(core.router.lifespan_context(core))
        if tbm_factory is None:
            from tbm_reference_mvp.service import create_app as create_tbm
            tbm = create_tbm(db_url='sqlite:///'+str(folder/'tbm.sqlite'), testing=True)
        else:
            tbm = tbm_factory(folder)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=tbm), base_url='http://127.0.0.1') as client:
            status = (await client.get('/api/status')).json()
        return Guest(folder, token, secrets.token_urlsafe(32), clock(), core, tbm, status['token'], db, stack)

    @asynccontextmanager
    async def lifespan(app):
        if prewarm:
            warm.append(await prepare_guest())
        try:
            yield
        finally:
            for guest in [*sessions.values(), *warm]:
                await release(guest)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.sessions = sessions

    @app.middleware('http')
    async def boundary(request, next_call):
        if request.headers.get('host') not in {parsed.netloc, *(f'{host}:{port}' for host in ('127.0.0.1','localhost') for port in range(8090,8099))}:
            return Response('Unknown demo host', status_code=403)
        if request.method not in ('GET', 'POST', 'PUT'):
            return Response(status_code=405)
        if request.method != 'GET' and request.headers.get('origin') != origin:
            return Response('Same-origin request required', status_code=403)
        if request.headers.get('content-encoding', 'identity') != 'identity':
            return Response(status_code=415)
        try:
            declared = int(request.headers.get('content-length', '0'))
        except ValueError:
            return Response(status_code=400)
        if declared < 0 or declared > 50000:
            return Response(status_code=413)
        try:
            result = await next_call(request)
        except Exception:
            result = JSONResponse({'error': {'code': 'DEMO_ERROR', 'message': '체험 처리에 실패했습니다. 입력을 유지하고 다시 시도해 주세요.'}}, status_code=500)
        if result.status_code >= 400:
            request_id = secrets.token_hex(12)
            logging.getLogger(__name__).warning('public_api_error request_id=%s method=%s path=%s status=%s',
                request_id, request.method, request.url.path, result.status_code)
            if 'application/json' not in result.headers.get('content-type', ''):
                message = {401:'체험 연결이 만료됐습니다. 입력을 보관한 뒤 다시 접속해 주세요.',
                    403:'체험 연결 또는 요청 권한을 확인할 수 없습니다.',
                    404:'요청한 체험 자료 또는 API를 찾을 수 없습니다.',
                    413:'입력 내용이 허용 크기를 초과했습니다.'}.get(result.status_code, '체험 요청을 처리하지 못했습니다.')
                result = JSONResponse({'error':{'code':f'DEMO_HTTP_{result.status_code}', 'message':message}},status_code=result.status_code)
            result.headers['X-Request-ID'] = request_id
        if 'Cache-Control' not in result.headers:
            result.headers['Cache-Control'] = 'no-store'
        result.headers.update({'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
            'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' blob: data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})
        return result

    @app.get('/')
    async def index():
        return FileResponse(frontend/'index.html')

    @lru_cache(maxsize=64)
    def compressed(path):
        return gzip.compress(path.read_bytes(), compresslevel=5, mtime=0)

    @app.get('/assets/{name:path}')
    async def asset(name: str, request: Request):
        path = (frontend/'assets'/name).resolve() if frontend_dir else (ASSETS/name).resolve()
        if not path.is_relative_to(frontend) or not path.is_file() or path.suffix not in ('.js','.css','.png','.svg','.jpg','.webp','.woff2'):
            return Response(status_code=404)
        headers = {'Cache-Control': 'public, max-age=31536000, immutable'} if frontend_dir else {}
        if path.suffix in ('.js', '.css', '.svg'):
            headers['Vary'] = 'Accept-Encoding'
            if 'gzip' in request.headers.get('accept-encoding', ''):
                headers['Content-Encoding'] = 'gzip'
                return Response(compressed(path), media_type={'.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml'}[path.suffix], headers=headers)
        return FileResponse(path, headers=headers)

    @app.get('/health')
    async def health():
        return {'status': 'ready', 'environment': 'isolated-public-demo', 'login_required': False,
            'production_data_connected': False}

    @app.post('/demo/session')
    async def start(request: Request):
        old = request.cookies.get(COOKIE)
        async with creation_lock:
            guest = sessions.get(old)
            if guest and clock() - guest.created >= TTL:
                guest = None
            if guest is None:
                # Admission is bounded even if clients discard their cookies.
                if len(sessions) >= max_sessions:
                    return JSONResponse({'error': {'message': '체험 인원이 많습니다. 담당자에게 알려 주세요.'}}, status_code=429)
                sid = secrets.token_urlsafe(32)
                guest = warm.pop() if warm else await prepare_guest()
                guest.created = clock()
                sessions[sid] = guest
            else:
                sid = old
        result = JSONResponse({'csrf': guest.csrf, 'expires_in_seconds': TTL, 'sample_data': True})
        result.set_cookie(COOKIE, sid, secure=True, httponly=True, samesite='lax', max_age=TTL)
        return result

    async def dispatch(request, path, target):
        guest = sessions.get(request.cookies.get(COOKIE))
        if not guest or clock()-guest.created >= TTL:
            return JSONResponse({'error': {'message': '체험 세션이 만료됐습니다. 새로 접속해 주세요.'}}, status_code=401)
        if request.method != 'GET' and not secrets.compare_digest(request.headers.get('x-demo-token', ''), guest.csrf):
            return Response(status_code=403)
        guest.calls += 1
        if guest.calls > 1500:
            return JSONResponse({'error': {'message': '체험 요청 한도에 도달했습니다.'}}, status_code=429)
        size = 0
        parts = []
        async for part in request.stream():
            size += len(part)
            if size > 50000:
                return Response(status_code=413)
            parts.append(part)
        generating = request.method == 'POST' and (path == '/api/v1/drafts' or path == '/api/preview')
        if generating and (guest.generations >= 6 or generation_lock.locked()):
            return JSONResponse({'error': {'message': 'AI 처리 중입니다. 잠시 후 다시 시도해 주세요. 세션별 생성은 최대 6회입니다.'}}, status_code=429)
        headers = {'Host': '127.0.0.1', 'Origin': 'http://127.0.0.1', 'X-Project-Key': guest.token,
            'X-TBM-Token': guest.tbm_token, 'Content-Type': request.headers.get('content-type', 'application/json')}
        if request.headers.get('idempotency-key'):
            headers['Idempotency-Key'] = request.headers['idempotency-key']
        async def forward():
            app = guest.core if target == 'core' else guest.tbm
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1', timeout=420) as client:
                if target=='core' and path=='/api/v1/search/risk-candidates':
                    # The public sample uses its own six synthetic cases, never
                    # the production E5 corpus or a fabricated E5 identity.
                    from .risk_candidate_api import RiskCandidateRequest
                    from .candidate_api import digest
                    try:data=RiskCandidateRequest.model_validate_json(b''.join(parts))
                    except ValueError:return JSONResponse({'error':{'code':'INVALID_DEMO_QUERY'}},status_code=422)
                    identity={'engine':'demo-keyword','corpus':'six-synthetic-cases-v1'}
                    fingerprint=digest(identity)
                    if data.expected_search_fingerprint and data.expected_search_fingerprint!=fingerprint:
                        return JSONResponse({'error':{'code':'SEARCH_VERSION_CONFLICT'}},status_code=409)
                    if data.excluded_candidate_ids and not data.expected_search_fingerprint:
                        return JSONResponse({'error':{'code':'SEARCH_FINGERPRINT_REQUIRED'}},status_code=422)
                    raw=await client.get('/api/v1/search',params={'q':data.query,'limit':20},headers=headers)
                    if raw.status_code!=200:return Response(raw.content,status_code=raw.status_code,media_type='application/json')
                    items=raw.json()['items']
                    catalog=Repository(guest.db).source_measure_items([item['evidence']['chunk_id'] for item in items])
                    for item in items:
                        chunk=item['evidence']['chunk_id'];entry=catalog.get(chunk,{})
                        item.update(candidate_id=digest([fingerprint,chunk]),citation_chunk_id=chunk,
                            risk_factor=entry.get('hazard') or item['evidence']['text'],supporting_documents=[],current_measures_verified=False)
                    excluded=set(data.excluded_candidate_ids)
                    if not excluded <= {item['candidate_id'] for item in items}:
                        return JSONResponse({'error':{'code':'INVALID_CANDIDATE_EXCLUSION'}},status_code=409)
                    remaining=[item for item in items if item['candidate_id'] not in excluded][:5]
                    return JSONResponse({'contract_version':'risk-candidates-v1','query':data.query,
                        'search_identity':identity,'search_fingerprint':fingerprint,'items':remaining,
                        'state':'results' if remaining else 'no_results','quality_validated':False,
                        'selection':{'excluded_candidate_ids':data.excluded_candidate_ids},
                        'notice':'심사위원 체험용 가상 사례의 키워드 검색입니다. 기업 원본·운영 E5 품질평가 결과가 아닙니다.'})
                reply = await client.request(request.method, path, params=request.query_params, headers=headers, content=b''.join(parts))
            if target == 'tbm' and path == '/api/status' and reply.status_code == 200:
                status = reply.json()
                status['token'] = guest.csrf
                return JSONResponse(status)
            return Response(reply.content, status_code=reply.status_code,
                headers={k: v for k, v in reply.headers.items() if k.lower() in ('content-type', 'content-disposition', 'retry-after')})
        async with guest.lock:
            if generating:
                async with generation_lock:
                    guest.generations += 1
                    try:
                        return await asyncio.wait_for(forward(), timeout=420)
                    except TimeoutError:
                        return JSONResponse({'error': {'message': 'AI 처리 시간이 초과됐습니다. 입력은 유지됩니다.'}}, status_code=504)
            return await forward()

    @app.api_route('/api/v1/{path:path}', methods=['GET', 'POST', 'PUT'])
    async def core_proxy(path: str, request: Request):
        if path == 'notifications' and request.method == 'GET':
            guest = sessions.get(request.cookies.get(COOKIE))
            if not guest or clock()-guest.created >= TTL:
                return Response(status_code=401)
            return JSONResponse({'items': [], 'total': 0, 'offset': 0, 'unread_count': 0})
        permitted = (
            request.method == 'GET' and re.fullmatch(r'(capabilities|search|sites|sites/[A-Za-z0-9_-]+|sources/chunks/[A-Za-z0-9_-]+|assessments|drafts/[A-Za-z0-9_-]+(?:/(?:source-measures|review))?|assessments/[A-Za-z0-9_-]+(?:/(?:export\.(?:xlsx|csv)|checks|revisions(?:/[0-9]+)?|history|measure-review))?)', path)
            or request.method == 'POST' and (path in ('sites', 'drafts', 'assessments', 'assessment-checks', 'search/clarify', 'search/refine', 'search/candidates', 'search/risk-candidates') or re.fullmatch(r'drafts/[A-Za-z0-9_-]+/assessment-preview', path))
            or request.method == 'PUT' and re.fullmatch(r'(?:assessments|sites)/[A-Za-z0-9_-]+', path))
        if not permitted:
            return Response(status_code=404)
        return await dispatch(request, '/api/v1/'+path, 'core')

    @app.api_route('/tbm/api/{path:path}', methods=['GET', 'POST'])
    async def tbm_proxy(path: str, request: Request):
        permitted = (request.method == 'POST' and (path in ('search', 'preview', 'documents', 'intake', 'conditions') or re.fullmatch(r'documents/[A-Za-z0-9_-]+/(?:archive|restore)', path))
            or request.method == 'GET' and re.fullmatch(r'(status|source-catalog|documents|documents/[A-Za-z0-9_-]+(?:/(?:export\.pptx|measurement-context))?|visuals/[a-z_]+\.png)', path))
        if not permitted:
            return Response(status_code=404)
        return await dispatch(request, '/api/'+path, 'tbm')

    @app.get('/ready')
    async def ready():
        return {'status': 'ready'}

    # Explicit SPA routes only: unknown /api and private service paths stay 404.
    @app.get('/{path:path}')
    async def spa(path: str):
        if frontend_dir and (path in ('homepage','assessment/new','assessment/draft','assessment/confirm','assessments','tbm','tbm-management') or re.fullmatch(r'assessments/[A-Za-z0-9_-]+/(?:history|reviews/[0-9]+)', path)):
            return FileResponse(frontend/'index.html')
        return Response(status_code=404)

    return app
