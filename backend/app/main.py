from . import private_tracing
from .service_permissions import assessment_export as can_export_assessment
'''MySQL-backed single-team development API. No unapproved data transmission.'''
import os
import re
import secrets
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .db import Database, database_url_from_env
from .errors import DomainError
from .generation import DraftService
from .draft_review import review_packet, review_csv
from .access_store import AccessStore
from .access_api import install_access_routes
from .integrations import DisabledSearch
from .analysis_search import AnalysisBM25Search, search_from_env
from .security import RequestBoundaryMiddleware
from .providers import local_model_from_env
from .models import AssessmentInput, AssessmentUpdate, DraftRequest, SiteInput, SiteUpdate
from .assessment_csv import build_assessment_csv, MIME_TYPE as CSV_MIME
from .repository import Repository
from .measure_tracking import review as measure_review
from .release import running_commit
from .public_corpus import install_public_routes
from .candidate_api import install_candidate_routes, CONTRACT_VERSION as CANDIDATE_CONTRACT
from .risk_candidate_api import install_risk_candidate_routes, CONTRACT_VERSION as RISK_CANDIDATE_CONTRACT
from .e5_search import AnalysisE5Search
from .tbm_api import install_tbm_routes
from .tbm_assistant import install_assistant
from .tbm_adaptation import install_adaptation
from .tbm_generation import install_generation as install_tbm_generation, available as tbm_generation_available
from .tbm_media import MediaCatalog
from .tbm_export import TEMPLATE_VERSION as TBM_PPTX_TEMPLATE
from .work_input import install_work_input, available as work_input_available, CONTRACT as WORK_INPUT_CONTRACT
from . import field_observations
from .tbm_schema import check_ready as check_tbm_ready
from .clarification import (ClarificationRequest, RefinedSearchRequest, ClarificationResponse,
                            RefinedSearchResponse, clarify, context_record)
from .search_service import retrieve as retrieve_results
from .assessment_checks import AssessmentChecks, check_assessment, attach_check_headers, POLICY_VERSION as INPUT_CHECK_POLICY
from .assessment_query import list_assessments
from .assessment_preview import PreviewRequest, AssessmentPreview, build_preview, CONTRACT_VERSION as PREVIEW_CONTRACT
from .assessment_export import build_assessment_xlsx, MIME_TYPE as XLSX_MIME, TEMPLATE_VERSION


def create_app(*, database=None, database_url=None, api_key=None, search_provider=None, draft_provider=None,
               model_timeout_seconds=None,access_store=None,enforce_user_auth=None):
    startup_commit = running_commit()
    if model_timeout_seconds is None:
        model_timeout_seconds=float(os.environ.get('MODEL_TIMEOUT_SECONDS','30'))
    excel_flag = os.environ.get('ASSESSMENT_EXCEL_EXPORT_ENABLED', '0')
    if excel_flag not in ('0', '1'):
        raise RuntimeError('ASSESSMENT_EXCEL_EXPORT_ENABLED must be 0 or 1.')
    excel_enabled = excel_flag == '1'
    csv_flag = os.environ.get('ASSESSMENT_CSV_EXPORT_ENABLED', '0')
    if csv_flag not in ('0', '1'):
        raise RuntimeError('ASSESSMENT_CSV_EXPORT_ENABLED must be 0 or 1.')
    csv_enabled = csv_flag == '1'
    tbm_flag = os.environ.get('TBM_PREPARATION_ENABLED', '0')
    if tbm_flag not in ('0', '1'):
        raise RuntimeError('TBM_PREPARATION_ENABLED must be 0 or 1.')
    tbm_enabled = tbm_flag == '1'
    media_catalog = MediaCatalog.from_path(os.environ.get('TBM_MEDIA_CATALOG_PATH')) if tbm_enabled else MediaCatalog()
    llm_education_flag = os.environ.get('TBM_LLM_EDUCATION_ENABLED', '0')
    if llm_education_flag not in ('0', '1'):
        raise RuntimeError('TBM_LLM_EDUCATION_ENABLED must be 0 or 1.')
    llm_education_enabled = tbm_enabled and llm_education_flag == '1'
    work_input_flag = os.environ.get('WORK_INPUT_ASSISTANT_ENABLED', '0')
    if work_input_flag not in ('0', '1'):
        raise RuntimeError('WORK_INPUT_ASSISTANT_ENABLED must be 0 or 1.')
    work_input_enabled = work_input_flag == '1'
    pptx_flag = os.environ.get('TBM_PPTX_EXPORT_ENABLED', '0')
    if pptx_flag not in ('0', '1'):
        raise RuntimeError('TBM_PPTX_EXPORT_ENABLED must be 0 or 1.')
    pptx_enabled = tbm_enabled and pptx_flag == '1'
    owns_db=database is None
    observations_enabled=False
    token=api_key or os.environ.get('BACKEND_API_KEY','')
    if len(token)<32 or not token.isascii(): raise RuntimeError('Set BACKEND_API_KEY to a private random value of at least 32 characters.')
    if database is None:
        url=database_url or database_url_from_env()
        db=Database(url)
    else:
        db=database
    repo=Repository(db); search=search_provider if search_provider is not None else DisabledSearch()
    team_identity_secret=os.environ.get('TEAM_IDENTITY_SECRET') if os.environ.get('TEAM_IDENTITY_ENABLED')=='1' else None
    if os.environ.get('TEAM_IDENTITY_ENABLED')=='1' and (not team_identity_secret or len(team_identity_secret)<32):
        raise RuntimeError('Configure a private gateway identity secret')
    access_enabled=os.environ.get('AUTH_API_ENABLED','0')
    password_flag=os.environ.get('PASSWORD_LOGIN_ENABLED','0')
    if password_flag not in ('0','1'):raise RuntimeError('PASSWORD_LOGIN_ENABLED must be 0 or 1')
    password_login_enabled=password_flag=='1'
    required_flag=os.environ.get('PASSWORD_LOGIN_REQUIRED','0')
    if required_flag not in ('0','1'):raise RuntimeError('PASSWORD_LOGIN_REQUIRED must be 0 or 1')
    password_login_required=required_flag=='1'
    enforcement=os.environ.get('AUTH_ENFORCEMENT_ENABLED','0')
    if access_enabled not in ('0','1') or enforcement not in ('0','1'):
        raise RuntimeError('Authentication flags must be 0 or 1')
    owns_access=access_store is None and access_enabled=='1'
    if owns_access:
        access_store=AccessStore(os.environ['AUTH_DATABASE_URL'])
    if enforce_user_auth is None:enforce_user_auth=enforcement=='1'
    if enforce_user_auth and access_store is None:raise RuntimeError('User authentication must be configured first')
    if password_login_required and not (password_login_enabled and enforce_user_auth and access_store is not None):
        raise RuntimeError('Required password login needs enabled login and enforced user authentication')
    if access_store is not None and access_store.engine.url==db.engine.url:
        raise RuntimeError('Use a separate account/notification database')
    if draft_provider is None: draft_provider=local_model_from_env()
    tbm_generation_provider = draft_provider
    if llm_education_enabled and os.environ.get('TBM_LLM_MODEL'):
        tbm_generation_provider = local_model_from_env(model_override=os.environ['TBM_LLM_MODEL'])
    work_input_provider = draft_provider
    if work_input_enabled and os.environ.get('WORK_INPUT_MODEL'):
        work_input_provider = local_model_from_env(model_override=os.environ['WORK_INPUT_MODEL'])
    tbm_input_provider = draft_provider
    if tbm_enabled and os.environ.get('TBM_INPUT_MODEL'):
        tbm_input_provider = local_model_from_env(model_override=os.environ['TBM_INPUT_MODEL'])
    drafts=DraftService(repo,draft_provider,model_timeout_seconds)
    @asynccontextmanager
    async def lifespan(app):
        nonlocal search, observations_enabled
        try:
            private_tracing.configure_from_env()
            if access_store is not None:access_store.check_ready()
            if db.is_test: db.initialize()
            else: db.check_ready(deep=True)
            with db.engine.connect() as connection:
                observations_enabled=field_observations.installed(connection)
            if tbm_enabled: check_tbm_ready(db, deep=True)
            if search_provider is None:
                search=search_from_env(repo)
            app.state.search_provider=search
            yield
        finally:
            private_tracing.shutdown()
            if owns_db: db.close()
            if owns_access:access_store.engine.dispose()
    app=FastAPI(title='위험성평가 작성 지원 API',version='0.8.0',lifespan=lifespan,
                description='로컬 단일 팀용 작성 지원 API. TBM 준비 초안은 선택적으로 제공하며, 실제 교육 실시·AI 최종 판정·승인은 제공하지 않습니다.')
    app.state.repository=repo
    app.add_middleware(RequestBoundaryMiddleware)
    allowed=[s.strip() for s in os.environ.get('CORS_ORIGINS','http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000').split(',') if s.strip()]
    if '*' in allowed: raise RuntimeError('Wildcard CORS is not enabled in this development package.')
    app.add_middleware(CORSMiddleware,allow_origins=allowed,allow_credentials=False,
                       allow_methods=['GET','POST','PUT'],allow_headers=['X-Project-Key','Authorization','Content-Type','Idempotency-Key','X-Request-ID'],expose_headers=['X-Request-ID','Retry-After','X-Assessment-Warning-Count','X-Assessment-Review-Url','Content-Disposition','X-Assessment-Template','X-TBM-Template','X-TBM-Version'])

    async def guard(request:Request,x_project_key: Annotated[str | None,Header()]=None):
        if not x_project_key or not x_project_key.isascii() or not secrets.compare_digest(x_project_key,token):
            raise DomainError('UNAUTHORIZED','프로젝트 접근 키가 필요합니다.',401)
        if enforce_user_auth and request.url.path not in ('/api/v1/auth/login','/api/v1/capabilities'):
            if team_identity_secret:
                from .team_identity import resolve_actor
                actor=resolve_actor(request,access_store,team_identity_secret,password_login_enabled,password_login_required)
            else:actor=access_store.authenticate(request.headers.get('authorization'))
            if (request.url.path == '/api/v1/field-observations/export.csv' or
                    '/observations' in request.url.path or '/admin/kpi/' in request.url.path or
                    '/admin/telemetry/' in request.url.path) and actor['role']!='developer':
                raise DomainError('FORBIDDEN','개발자 전용 측정 기능입니다.',403)
            if (request.url.path.startswith('/api/v1/assessments/') and
                    request.url.path.endswith(('/export.xlsx','/export.csv')) and not can_export_assessment(actor)):
                raise DomainError('FORBIDDEN','평가표 파일 출력 권한이 필요합니다.',403)
    def idempotency(idempotency_key: Annotated[str | None,Header()]=None):
        if not idempotency_key or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',idempotency_key):
            raise DomainError('IDEMPOTENCY_KEY_REQUIRED','8~100자의 고유 Idempotency-Key가 필요합니다.',422)
        return idempotency_key

    @app.exception_handler(DomainError)
    async def domain_error(request,exc):
        return JSONResponse(status_code=exc.status,headers={'Retry-After':'5'} if exc.code=='MODEL_BUSY' else {},
                            content={'error':{'code':exc.code,'message':exc.message}})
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
        try:
            if access_store is not None:access_store.probe()
            db.check_ready()
            if tbm_enabled: check_tbm_ready(db)
        except (SQLAlchemyError,RuntimeError):
            return JSONResponse(status_code=503,content={'status':'not_ready'})
        return {'status':'ready'}

    api=APIRouter(prefix='/api/v1',dependencies=[Depends(guard)])
    install_access_routes(api,repo,access_store,team_identity_secret=team_identity_secret,password_login_enabled=password_login_enabled,
                          password_login_required=password_login_required,enforce_user_auth=enforce_user_auth,
                          tbm_preparation_enabled=tbm_enabled)
    @api.get('/capabilities')
    def capabilities():
        return {'backend_commit':startup_commit,
                'user_access':{'configured':access_store is not None,'workflow_enforced':bool(enforce_user_auth),
                    'identity_mode':('password' if password_login_required else ('tailscale_or_password' if password_login_enabled else 'tailscale')) if team_identity_secret else 'password',
                    'password_login_enabled':password_login_enabled or not bool(team_identity_secret),
                    'password_login_required':password_login_required,
                    'login_url':'/api/v1/auth/login','current_user_url':'/api/v1/auth/me','logout_url':'/api/v1/auth/logout',
                    'session_lifetime_seconds':28800,
                    'roles':['admin','worker','developer'],'notifications':'in_app_and_sse' if access_store is not None else 'disabled',
                    'browser_os_push':False,'workspace_url':'/api/v1/workspace' if access_store is not None else None,
                    'connection_contract':'workspace-v1' if access_store is not None else None},
                'kpi_measurement':{'configured':access_store is not None,'administrator_only':False,
                    'developer_only':True,'review_link_url':'/api/v1/telemetry/review-links',
                    'review_event_context':{'flow_id':'service','step_id':'saved_review','page_id':'assessment_saved_review'},
                    'calculate_url':'/api/v1/admin/kpi/calculate',
                    'funnel_comparison_url':'/api/v1/admin/kpi/funnel/compare',
                    'funnel_comparison_csv_url':'/api/v1/admin/kpi/funnel/compare.csv',
                    'tbm_context_enabled':access_store is not None and tbm_enabled,
                    'tbm_context_url_template':'/api/v1/admin/kpi/tbm/{tbm_id}/revisions/{version}/context',
                    'tbm_approval_context_url_template':'/api/v1/admin/kpi/tbm/{tbm_id}/revisions/{version}/approval-context',
                    'automatic_quality_or_approval':False},
                'storage':'sqlite_offline_test' if db.is_test else 'mysql','search_connected':not isinstance(search,DisabledSearch),
                'assessment_workflow':{'configured':access_store is not None,'contract':'assessment-request-v1',
                    'requests_url':'/api/v1/assessment-requests','metrics_url':'/api/v1/admin/workflow/assessment-metrics',
                    'human_review_required':True,'self_approval_allowed':False,'automatic_notifications':False,
                    'assessment_source_modified':False,'legacy_save_is_submission':False,
                    'review_observations_url':'/api/v1/admin/review-observations',
                    'review_observations_contract':'review-observation-v1',
                    'review_activity_automatically_observed':False},
                'workflow_trace':{'configured':access_store is not None,'administrator_only':True,
                    'contract':'assessment-workflow-trace-v1','read_only':True,
                    'json_url':'/api/v1/admin/assessment-requests/{request_id}/trace',
                    'csv_url':'/api/v1/admin/assessment-requests/{request_id}/trace.csv',
                    'real_world_execution_verified':False},
                'corrective_action_workflow':{'configured':access_store is not None,'contract':'corrective-action-v1',
                    'actions_url':'/api/v1/corrective-actions','metrics_url':'/api/v1/admin/workflow/action-metrics',
                    'automatic_notifications':False,'reported_is_confirmed':False,'evidence_contents_verified':False},
                'tbm_delivery_workflow':{'configured':access_store is not None and tbm_enabled,'contract':'tbm-delivery-v1',
                    'delivery_url':'/api/v1/tbm-deliveries','preparation_is_delivery':False,
                    'participant_identity_verified':False,'legal_training_credit_verified':False},
                'assessment_report_workflow':{'configured':access_store is not None,'contract':'assessment-report-draft-v1',
                    'reports_url':'/api/v1/assessment-reports','csv_enabled':csv_enabled,
                    'official_template_confirmed':False,'source_approval_required':True},
                'search':search.status() if isinstance(search,AnalysisBM25Search) else None,
                'model_connected':draft_provider is not None,'scope':'local_single_team',
                'model_status':{'configured':draft_provider is not None,'reachability':'not_probed','quality_validated':False},
                'clarification':{'available':True,'mode':'rule_based','stateless':True,'automatic_relevance':False},
                'work_input':{'enabled':work_input_enabled and work_input_available(work_input_provider),
                              'contract':WORK_INPUT_CONTRACT,'stateless':True,'verbatim_only':True,
                              'model':getattr(work_input_provider,'name',None) if work_input_enabled else None,
                              'automatic_save':False,'quality_validated':False},
                'assessment_checks':{'enabled':True,'scope':'input_presence_only','policy_version':INPUT_CHECK_POLICY,
                                     'recorded_state_hints':True},
                'assessment_input_review':{'configured':access_store is not None,'administrator_only':True,
                    'policy_version':INPUT_CHECK_POLICY,'immutable_revision_required':True,
                    'json_url':'/api/v1/admin/assessments/input-review',
                    'csv_url':'/api/v1/admin/assessments/input-review.csv',
                    'max_revisions':50,'max_risk_items':3000,'automatic_safety_verdict':False},
                'assessment_measures':{'enabled':True,'contract':'assessment-measure-tracking-v1',
                    'user_reported_only':True,'automatic_completion':False},
                'assessment_preview':{'enabled':True,'contract':PREVIEW_CONTRACT,'read_only':True},
                'assessment_list_filters':True,
                'site_update':{'enabled':True,'conflict_check':'expected_name_and_location'},
                'site_create':{'idempotency_key':'optional','replay':'original_response',
                               'same_key_different_payload_status':409},
                'field_observations':{'enabled':observations_enabled,'assessment_reference':'immutable_revision'},
                'assessment_csv':{'enabled':csv_enabled,'formula_escape':True,'role_authorization':bool(enforce_user_auth)},
                'candidate_window':{'enabled':True,'contract':CANDIDATE_CONTRACT,
                                    'result_stage':'document_retrieval','final_model_selected':isinstance(search,AnalysisE5Search)},
                'risk_candidates':{'enabled':isinstance(search,AnalysisE5Search),'contract':RISK_CANDIDATE_CONTRACT,
                                   'raw_pool_k':20,'candidate_top_k':5,'quality_validated':False,
                                   'human_exclusion':isinstance(search,AnalysisE5Search),
                                   'exclusion_requires_search_fingerprint':True,'review_flags':True},
                'public_source_catalog':{'enabled':True,'purpose_filter':True,'relevance_search':False},
                'assessment_excel':{'enabled':excel_enabled,'template':TEMPLATE_VERSION,
                                    'role_authorization':bool(enforce_user_auth),'production_ready':False},
                'tbm_preparation':{'enabled':tbm_enabled,'versioned':True,
                                   'request_adaptation':tbm_enabled and bool(getattr(draft_provider,'local_only',False)) and callable(getattr(draft_provider,'json_chat',None)),
                                   'conversational_input':tbm_enabled and work_input_available(tbm_input_provider),
                                   'input_model':getattr(tbm_input_provider,'name',None) if tbm_enabled else None,
                                   'input_date':{'supported':True,'opt_in':'include_work_date','policy':'explicit_year_month_day_only'},
                                   'meeting_records':False,'generation':llm_education_enabled and tbm_generation_available(tbm_generation_provider),'pptx':pptx_enabled,
                                   'pptx_template':TBM_PPTX_TEMPLATE if pptx_enabled else None,
                                   'education_template':tbm_enabled,'education_edit':tbm_enabled,
                                   'education_mode':'extractive_template',
                                   'llm_generation':llm_education_enabled and tbm_generation_available(tbm_generation_provider),
                                   'llm_generation_model':getattr(tbm_generation_provider,'name',None) if llm_education_enabled else None,
                                   'llm_generation_workflow':'preview_review_save',
                                   'media_selection':tbm_enabled and media_catalog.configured,
                                   'role_authorization':False,'production_ready':False},
                'automatic_risk_verdict':False,'tbm':False,'photos_api':False,'data_egress_enabled':False}
    @api.get('/data/summary')
    def summary(): return repo.summary()
    @api.post('/sites',status_code=201)
    def create_site(data:SiteInput,idempotency_key:Annotated[str|None,Header()]=None):
        if idempotency_key is not None and not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',idempotency_key):
            raise DomainError('INVALID_REQUEST_KEY','올바른 Idempotency-Key가 필요합니다.',422)
        return repo.create_site(data,idempotency_key)
    @api.get('/sites')
    def sites(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)): return repo.sites(limit,offset)
    @api.get('/sites/{site_id}')
    def site(site_id:str): return repo.get_site(site_id)
    @api.put('/sites/{site_id}')
    def update_site(site_id:str,data:SiteUpdate): return repo.update_site(site_id,data)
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
        return retrieve_results(repo, search, q, limit)

    @api.post('/search/clarify',response_model=ClarificationResponse)
    def clarification(data:ClarificationRequest):
        return clarify(repo, data)

    @api.post('/search/refine',response_model=RefinedSearchResponse)
    def refined_search(data:RefinedSearchRequest):
        context = context_record(data)
        result = retrieve_results(repo, search, context['effective_query'], data.limit)
        return {**result, 'request_context': context,
                'notice': result['notice'] + ' 사용자 답변은 원본 사례와 별도의 작업정보입니다.'}

    @api.post('/drafts')
    async def draft(data:DraftRequest,idempotency_key:Annotated[str|None,Header()]=None):
        if idempotency_key is not None and not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',idempotency_key):
            raise DomainError('INVALID_REQUEST_KEY','올바른 Idempotency-Key가 필요합니다.',422)
        return await drafts.generate(data,idempotency_key)
    @api.get('/drafts/{run_id}')
    def draft_run(run_id:str): return repo.draft_run(run_id)
    @api.get('/drafts/{run_id}/review')
    def draft_quality_review(run_id:str,response:Response):
        response.headers['Cache-Control']='no-store'
        return review_packet(repo.draft_run(run_id))
    @api.get('/drafts/{run_id}/source-measures')
    def draft_source_measures(run_id:str,response:Response):
        from .source_measure_review import source_measures
        response.headers['Cache-Control']='no-store'
        return source_measures(repo,repo.draft_run(run_id))
    @api.get('/drafts/{run_id}/review.csv')
    def draft_quality_review_csv(run_id:str):
        payload=review_csv(review_packet(repo.draft_run(run_id)))
        return Response(payload,media_type='text/csv',headers={
            'Cache-Control':'no-store','Content-Disposition':'attachment; filename="draft-quality-review.csv"'})
    @api.post('/drafts/{run_id}/assessment-preview',response_model=AssessmentPreview)
    @private_tracing.trace_stage("assessment.preview")
    def assessment_preview(run_id:str,data:PreviewRequest,response:Response):
        run = repo.draft_run(run_id)
        repo.require_site(data.site_id)
        response.headers['Cache-Control'] = 'no-store'
        return build_preview(run,data)
    @api.post('/assessment-checks',response_model=AssessmentChecks)
    def input_checks(data:AssessmentInput, response:Response):
        response.headers['Cache-Control'] = 'no-store'
        return check_assessment(data)

    @api.post('/assessments',status_code=201)
    @private_tracing.trace_stage("assessment.save")
    def create_assessment(data:AssessmentInput,response:Response,key:str=Depends(idempotency)):
        result = repo.save(data,key)
        attach_check_headers(response,result)
        return result
    @api.put('/assessments/{assessment_id}')
    def update_assessment(assessment_id:str,data:AssessmentUpdate,response:Response,key:str=Depends(idempotency)):
        result = repo.save(data,key,assessment_id)
        attach_check_headers(response,result)
        return result
    @api.get('/assessments')
    def assessments(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),
                    site_id:str|None=Query(None,max_length=120), q:str|None=Query(None,max_length=300),
                    date_from:str|None=Query(None,max_length=10),date_to:str|None=Query(None,max_length=10),
                    document_state:Literal['draft','saved']|None=None):
        return list_assessments(repo,limit=limit,offset=offset,site_id=site_id,q=q,
                                date_from=date_from,date_to=date_to,document_state=document_state)
    @api.get('/assessments/{assessment_id}')
    def assessment(assessment_id:str,response:Response):
        result = repo.get(assessment_id)
        attach_check_headers(response,result)
        return result

    @api.get('/assessments/{assessment_id}/measure-review')
    def stored_measure_review(assessment_id:str,response:Response,version:int|None=Query(None,ge=1)):
        result = repo.get(assessment_id) if version is None else repo.revision(assessment_id,version)
        response.headers['Cache-Control'] = 'no-store'
        return measure_review(result)

    @api.get('/assessments/{assessment_id}/checks',response_model=AssessmentChecks)
    def stored_checks(assessment_id:str,response:Response,version:int|None=Query(None,ge=1)):
        result = repo.get(assessment_id) if version is None else repo.revision(assessment_id,version)
        response.headers['Cache-Control'] = 'no-store'
        return check_assessment(result)

    @api.get('/assessments/{assessment_id}/export.xlsx',response_class=Response,
             responses={200:{'content':{XLSX_MIME:{}},'description':'선택한 위험성평가 양식 및 저장 내용 상세본'}})
    def export_assessment(assessment_id:str,expected_version:int=Query(ge=1)):
        if not excel_enabled:
            raise DomainError('EXCEL_EXPORT_DISABLED','출력 양식·권한 합의 전에는 Excel 출력이 비활성화됩니다.',503)
        result = repo.get(assessment_id)
        if result['version'] != expected_version:
            raise DomainError('VERSION_CONFLICT','확인한 버전과 현재 버전이 다릅니다. 최신 내용을 확인하세요.',409)
        content = build_assessment_xlsx(result)
        filename = f"risk-assessment-v{result['version']}.xlsx"
        response = Response(content=content,media_type=XLSX_MIME,headers={
            'Content-Disposition':f'attachment; filename="{filename}"',
            'X-Content-Type-Options':'nosniff','Cache-Control':'no-store',
            'X-Assessment-Template':TEMPLATE_VERSION})
        attach_check_headers(response,result)
        return response
    @api.get('/assessments/{assessment_id}/export.csv',response_class=Response)
    def export_assessment_csv(assessment_id:str,expected_version:int=Query(ge=1)):
        if not csv_enabled:
            raise DomainError('CSV_EXPORT_DISABLED', 'CSV 출력이 비활성화되어 있습니다.', 503)
        result = repo.get(assessment_id)
        if result['version'] != expected_version:
            raise DomainError('VERSION_CONFLICT', '확인한 버전과 현재 버전이 다릅니다. 최신 내용을 확인하세요.', 409)
        response = Response(content=build_assessment_csv(result),media_type=CSV_MIME,headers={
            'Content-Disposition':f'attachment; filename="risk-assessment-v{result["version"]}.csv"',
            'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'})
        attach_check_headers(response,result)
        return response
    @api.get('/assessments/{assessment_id}/revisions')
    def revisions(assessment_id:str): return {'items':repo.revisions(assessment_id)}
    @api.get('/assessments/{assessment_id}/revisions/{version}')
    def revision(assessment_id:str,version:int): return repo.revision(assessment_id,version)
    install_candidate_routes(api, lambda q, limit: retrieve_results(repo, search, q, limit))
    install_risk_candidate_routes(api,repo,lambda:search)
    install_public_routes(api, repo)
    app.state.tbm_repository = install_tbm_routes(api, repo, enabled=tbm_enabled,
        idempotency_dependency=idempotency, pptx_enabled=pptx_enabled, media_catalog=media_catalog)
    install_assistant(api, tbm_input_provider, drafts.semaphore, enabled=tbm_enabled,
                      timeout_seconds=model_timeout_seconds)
    install_work_input(api, work_input_provider, drafts.semaphore, enabled=work_input_enabled,
                       timeout_seconds=model_timeout_seconds)
    install_adaptation(api, app.state.tbm_repository, draft_provider, drafts.semaphore, enabled=tbm_enabled)
    install_tbm_generation(api, app.state.tbm_repository, tbm_generation_provider, drafts.semaphore, enabled=llm_education_enabled)
    field_observations.install_routes(api, db, lambda: observations_enabled)
    app.include_router(api)
    return app
