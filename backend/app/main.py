'''MySQL-backed single-team development API. No unapproved data transmission.'''
import os
import re
import secrets
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .db import Database, database_url_from_env
from .errors import DomainError
from .generation import DraftService
from .integrations import DisabledSearch
from .analysis_search import AnalysisBM25Search, search_from_env
from .security import RequestBoundaryMiddleware
from .providers import local_model_from_env
from .models import AssessmentInput, AssessmentUpdate, DraftRequest, SiteInput
from .repository import Repository


def create_app(*, database=None, database_url=None, api_key=None, search_provider=None, draft_provider=None,
               model_timeout_seconds=None):
    if model_timeout_seconds is None:
        model_timeout_seconds=float(os.environ.get('MODEL_TIMEOUT_SECONDS','30'))
    owns_db=database is None
    token=api_key or os.environ.get('BACKEND_API_KEY','')
    if len(token)<32 or not token.isascii(): raise RuntimeError('Set BACKEND_API_KEY to a private random value of at least 32 characters.')
    if database is None:
        url=database_url or database_url_from_env()
        db=Database(url)
    else:
        db=database
    repo=Repository(db); search=search_provider or DisabledSearch()
    if draft_provider is None: draft_provider=local_model_from_env()
    drafts=DraftService(repo,draft_provider,model_timeout_seconds)
    @asynccontextmanager
    async def lifespan(app):
        nonlocal search
        if db.is_test: db.initialize()
        else: db.check_ready(deep=True)
        try:
            if search_provider is None:
                search=search_from_env(repo)
            app.state.search_provider=search
            yield
        finally:
            if owns_db: db.close()
    app=FastAPI(title='위험성평가 작성 지원 API',version='0.3.0',lifespan=lifespan,
                description='로컬 단일 팀용 개발 API. AI 최종 판정·승인·TBM 기능은 제공하지 않습니다.')
    app.state.repository=repo
    app.add_middleware(RequestBoundaryMiddleware)
    allowed=[s.strip() for s in os.environ.get('CORS_ORIGINS','http://localhost:5173,http://localhost:3000').split(',') if s.strip()]
    if '*' in allowed: raise RuntimeError('Wildcard CORS is not enabled in this development package.')
    app.add_middleware(CORSMiddleware,allow_origins=allowed,allow_credentials=False,
                       allow_methods=['GET','POST','PUT'],allow_headers=['X-Project-Key','Content-Type','Idempotency-Key','X-Request-ID'],expose_headers=['X-Request-ID'])

    async def guard(x_project_key: Annotated[str | None,Header()]=None):
        if not x_project_key or not x_project_key.isascii() or not secrets.compare_digest(x_project_key,token):
            raise DomainError('UNAUTHORIZED','프로젝트 접근 키가 필요합니다.',401)
    def idempotency(idempotency_key: Annotated[str | None,Header()]=None):
        if not idempotency_key or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',idempotency_key):
            raise DomainError('IDEMPOTENCY_KEY_REQUIRED','8~100자의 고유 Idempotency-Key가 필요합니다.',422)
        return idempotency_key

    @app.exception_handler(DomainError)
    async def domain_error(request,exc):
        return JSONResponse(status_code=exc.status,content={'error':{'code':exc.code,'message':exc.message}})
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        return JSONResponse(status_code=422,content={'error':{'code':'VALIDATION_ERROR','message':'입력 형식을 확인하세요.',
            'fields':[{'location':list(e['loc']),'type':e['type']} for e in exc.errors()]}})
    @app.exception_handler(SQLAlchemyError)
    async def db_error(request,exc):
        errno=getattr(getattr(exc,'orig',None),'args',(None,))[0]
        retryable=errno in (1205,1213,2006,2013)
        return JSONResponse(status_code=503,headers={'Retry-After':'1'} if retryable else {},content={'error':{
            'code':'DATABASE_RETRYABLE' if retryable else 'DATABASE_ERROR',
            'message':'저장소 처리에 실패했습니다. 입력과 요청 키를 보존한 뒤 다시 시도하세요.'}})

    @app.exception_handler(Exception)
    async def unexpected_error(request,exc):
        return JSONResponse(status_code=500,content={'error':{'code':'INTERNAL_ERROR',
            'message':'처리에 실패했습니다. 요청 식별자를 보존하고 담당자에게 문의하세요.',
            'request_id':getattr(request.state,'request_id',None)}})

    @app.get('/health')
    def health(): return {'status':'ok','service':'risk-assessment-backend'}

    @app.get('/ready')
    def ready():
        try: db.check_ready()
        except (SQLAlchemyError,RuntimeError):
            return JSONResponse(status_code=503,content={'status':'not_ready'})
        return {'status':'ready'}

    api=APIRouter(prefix='/api/v1',dependencies=[Depends(guard)])
    @api.get('/capabilities')
    def capabilities():
        return {'storage':'sqlite_offline_test' if db.is_test else 'mysql','search_connected':not isinstance(search,DisabledSearch),
                'search':search.status() if isinstance(search,AnalysisBM25Search) else None,
                'model_connected':draft_provider is not None,'scope':'local_single_team',
                'automatic_risk_verdict':False,'tbm':False,'photos_api':False,'data_egress_enabled':False}
    @api.get('/data/summary')
    def summary(): return repo.summary()
    @api.post('/sites',status_code=201)
    def create_site(data:SiteInput): return repo.create_site(data)
    @api.get('/sites')
    def sites(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)): return repo.sites(limit,offset)
    @api.get('/hazards')
    def hazards(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),
                work_step:str|None=Query(None,max_length=300),accident_type:str|None=Query(None,max_length=200)):
        return repo.catalog(limit=limit,offset=offset,work_step=work_step,accident_type=accident_type)
    @api.get('/hazards/{catalog_id}')
    def hazard(catalog_id:str): return repo.catalog_item(catalog_id)
    @api.get('/sources/chunks/{chunk_id}')
    def chunk(chunk_id:str): return repo.chunk(chunk_id)
    @api.get('/search')
    def retrieve(q:str=Query(min_length=1,max_length=10000),limit:int=Query(5,ge=1,le=20)):
        if not q.strip(): raise DomainError('EMPTY_QUERY','작업 내용을 입력하세요.',422)
        try: hits=search.search(q,limit)
        except DomainError: raise
        except Exception as exc: raise DomainError('SEARCH_FAILED','검색 처리에 실패했습니다.',502) from exc
        if not isinstance(hits,list): raise DomainError('INVALID_SEARCH_OUTPUT','검색 결과 형식이 잘못됐습니다.',502)
        items=[]; seen=set()
        for h in hits[:limit]:
            if not isinstance(h,dict) or not isinstance(h.get('chunk_id'),str):
                raise DomainError('INVALID_SEARCH_OUTPUT','검색 결과의 근거 ID가 필요합니다.',502)
            if h['chunk_id'] in seen: continue
            try: evidence=repo.chunk(h['chunk_id'])
            except DomainError as exc: raise DomainError('INVALID_SEARCH_REFERENCE','검색 인덱스와 원문 저장소가 일치하지 않습니다.',502) from exc
            item={'rank':len(items)+1,'evidence':evidence}
            if isinstance(search,AnalysisBM25Search):
                item.update({k:h[k] for k in ('document_id','document_uid','score','metadata',
                    'source_ids','source_records','source_count','catalog_id')})
                item['citation_chunk_id']=h['chunk_id']
            items.append(item); seen.add(h['chunk_id'])
        return {'items':items,'state':'results' if items else 'no_results',
                'search':search.status() if isinstance(search,AnalysisBM25Search) else None,
                'notice':'검색 순위는 안전성 판단이 아닙니다. 근거와 현장 조건을 확인하세요.'}
    @api.post('/drafts')
    async def draft(data:DraftRequest,idempotency_key:Annotated[str|None,Header()]=None):
        if idempotency_key is not None and not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',idempotency_key):
            raise DomainError('INVALID_REQUEST_KEY','올바른 Idempotency-Key가 필요합니다.',422)
        return await drafts.generate(data,idempotency_key)
    @api.get('/drafts/{run_id}')
    def draft_run(run_id:str): return repo.draft_run(run_id)
    @api.post('/assessments',status_code=201)
    def create_assessment(data:AssessmentInput,key:str=Depends(idempotency)): return repo.save(data,key)
    @api.put('/assessments/{assessment_id}')
    def update_assessment(assessment_id:str,data:AssessmentUpdate,key:str=Depends(idempotency)):
        return repo.save(data,key,assessment_id)
    @api.get('/assessments')
    def assessments(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),site_id:str|None=None):
        return repo.assessments(limit,offset,site_id)
    @api.get('/assessments/{assessment_id}')
    def assessment(assessment_id:str): return repo.get(assessment_id)
    @api.get('/assessments/{assessment_id}/revisions')
    def revisions(assessment_id:str): return {'items':repo.revisions(assessment_id)}
    @api.get('/assessments/{assessment_id}/revisions/{version}')
    def revision(assessment_id:str,version:int): return repo.revision(assessment_id,version)
    app.include_router(api)
    return app
