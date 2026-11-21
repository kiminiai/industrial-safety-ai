from .private_tracing import trace_stage, configure_from_env, shutdown
from contextlib import asynccontextmanager
"""Small independent TBM API with immutable reviewed revisions and local-only model."""
import asyncio
import hashlib
import io
import json
import os
import re
import secrets
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, MetaData, Table, Column, String, Integer, Text, DateTime, func, select, insert, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.mysql import LONGTEXT, DATETIME

from app.tbm_assistant import LABELS, Suggestions
from app.tbm_export import build_tbm_pptx, MIME_TYPE
from .model import TBMModel, configured_model
from .lesson import lesson_text
from .generation import compose_lesson, validate as validate_composition, Composition, Card, VERSION as LESSON_VERSION
from .retrieval import retrieve,related_resources,resource_catalog,acquisition_inventory,work_tags
from .visuals import select_visuals, ASSETS
from .ppt_layout import build_field_pptx, link_reference_footers, VERSION as LAYOUT_VERSION
from .accident_cases import load_cases, select_cases
from .intake import IntakeRequest,missing_field,make_question,confirmed_text,equipment_tags,guess_equipment,needs_equipment_name,normalized_answer,unique_answers,normalize_work_text,VERSION as INTAKE_VERSION

PROMPT_VERSION = 'tbm-reference-condition-v1'
PROMPT = ('Classify the Korean message into TBM fields. Return compact JSON only. '
          'Copy an exact substring as quote; never translate, paraphrase or add facts. '
          'For a work description, use work_text and copy the full message exactly. '
          'Example: {"proposals":[{"field":"work_text","quote":"지게차로 팔레트를 운반합니다."}]}. '
          'If unsure return {"proposals":[]}.')

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Conditions(Strict):
    message: str = Field(min_length=2, max_length=2000)

class Search(Strict):
    work_text: str = Field(min_length=2, max_length=4000)

class Preview(Search):
    title: str = Field(min_length=1, max_length=120)
    work_date: date
    reference_ids: list[str] = Field(min_length=1, max_length=5)
    conditions_confirmed: bool
    intake_id: str | None=Field(default=None,min_length=36,max_length=36)

class MeasurementContext(Strict):
    attempt_id: str = Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]*$')
    flow_version: str = Field(min_length=1,max_length=64,pattern=r'^tbm-reference-v1-[A-Za-z0-9_-]+$')
    ui_version: str = Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]*$')

class Save(Preview):
    reviewed: bool
    review_text: str = Field(min_length=0, max_length=10000)
    expected_version: int = Field(ge=0)
    document_id: str | None = None
    request_id: str = Field(min_length=8, max_length=80)
    preview_id: str = Field(min_length=10, max_length=80)
    measurement_context: MeasurementContext | None = None

class Archive(Strict):
    expected_version: int = Field(ge=1)

class Education(Strict):
    item_ids: list[str] = Field(min_length=1, max_length=3)

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def save_fingerprint(data):
    value=data.model_dump(mode='json')
    if data.measurement_context is None:value.pop('measurement_context')
    return fingerprint(value)


def review_basis(references, proposals):
    return {'references': references, 'ai_selections': proposals,
            'insufficient': all(r['kind']=='진행기준' for r in references),
            'source_basis': 'preview_reference_snapshot',
            'safety_assessed': False, 'implementation_confirmed': False}

def create_app(*, db_url=None, corpus_path=None, provider=None, testing=False, team_host=None, team_users=None):
    db_url = db_url or os.environ['TBM_MVP_DB_URL']
    if not testing and not db_url.startswith('mysql+pymysql:'):
        raise ValueError('Runtime requires a separate MySQL database')
    engine = create_engine(db_url, pool_pre_ping=True)
    metadata = MetaData()
    docs = Table('tbm_mvp_documents', metadata, Column('id', String(36), primary_key=True), Column('version', Integer, nullable=False))
    revisions = Table('tbm_mvp_revisions', metadata,
        Column('id', String(36), primary_key=True), Column('version', Integer, primary_key=True),
        Column('request_id', String(80), unique=True, nullable=False), Column('payload_hash', String(64), nullable=False),
        Column('snapshot', Text().with_variant(LONGTEXT(), 'mysql'), nullable=False))
    prepared_table = Table('tbm_mvp_previews', metadata, Column('id', String(36), primary_key=True),
        Column('snapshot', Text().with_variant(LONGTEXT(), 'mysql'), nullable=False))
    intake_table=Table('tbm_mvp_intakes',metadata,Column('id',String(36),primary_key=True),
        Column('snapshot',Text().with_variant(LONGTEXT(),'mysql'),nullable=False))
    replies=Table('tbm_mvp_intake_replies',metadata,Column('parent_id',String(36),primary_key=True),Column('answer_hash',String(64),nullable=False),Column('snapshot',Text().with_variant(LONGTEXT(),'mysql'),nullable=False))
    state = Table('tbm_mvp_document_state', metadata,
        Column('document_id', String(36), primary_key=True),
        *[Column(name, DateTime().with_variant(DATETIME(fsp=6), 'mysql'), nullable=True)
          for name in ('created_at', 'last_saved_at', 'archived_at')])
    metadata.create_all(engine)
    packaged=Path(__file__).resolve().parents[2]/'data'/'knowledge'/'corpus.json'
    sources = json.loads(Path(corpus_path or os.environ.get('TBM_MVP_CORPUS') or packaged).read_text(encoding='utf-8'))
    if not testing and packaged.exists():
        additions=json.loads(packaged.read_text(encoding='utf-8'))
        known={r['id']:r for r in sources}
        for row in additions:
            if row['id'] in known and known[row['id']]['text_sha256']!=row['text_sha256']:raise ValueError('Conflicting source snapshot')
            known[row['id']]=row
        sources=list(known.values())
    catalog = {row['id']: row for row in sources}
    # Optional original records are separate from normative safety evidence.
    # A broken optional dataset cannot take down existing TBM generation.
    try:
        accident_records = load_cases()
        accident_catalog_status = 'ready' if accident_records else 'not_configured'
    except (OSError, ValueError, UnicodeError):
        accident_records = []
        accident_catalog_status = 'unavailable'
    for row in sources:
        if hashlib.sha256(row['text'].encode()).hexdigest() != row['text_sha256']:
            raise ValueError('Source text hash mismatch')
    provider = provider or configured_model()
    @asynccontextmanager
    async def lifespan(api):
        configure_from_env()
        try:
            yield
        finally:
            shutdown()
    api = FastAPI(title='TBM 공식자료 검토 MVP', version='0.1.0', lifespan=lifespan)
    runtime_code_sha256=hashlib.sha256(b''.join(Path(__file__).with_name(name).read_bytes() for name in ('service.py','intake.py','lesson.py','ppt_layout.py','visuals.py','generation.py','source_explanations.py','retrieval.py','model.py','accident_cases.py'))).hexdigest()
    token = secrets.token_urlsafe(32)
    team_host=(team_host or os.environ.get('TBM_TEAM_HOST','')).strip().lower()
    team_users=set(team_users or filter(None,os.environ.get('TBM_TEAM_USERS','').lower().split(',')))
    from urllib.parse import urlsplit
    team_url=urlsplit('https://'+team_host)
    if team_host and (not (team_url.hostname or '').endswith('.ts.net')
                      or team_url.port not in (None,443,8443)
                      or team_url.username or team_url.password or team_url.path
                      or team_url.query or team_url.fragment or not team_users):
        raise ValueError('Explicit private Tailscale host and approved users required')

    @api.middleware('http')
    async def boundary(request: Request, call_next):
        host=request.headers.get('host','').lower()
        local=host.split(':')[0] in ('127.0.0.1','localhost') or testing and host=='testserver'
        if not local:
            if not team_host or host!=team_host:
                return Response('Unknown TBM host',status_code=403)
            # Only localhost is bound. Identity headers are injected by Tailscale Serve.
            if not request.client or request.client.host not in ('127.0.0.1','::1','testclient'):
                return Response('Trusted local proxy required',status_code=403)
            login=request.headers.get('tailscale-user-login','').lower()
            if login not in team_users:
                return Response('Approved Tailscale team account required',status_code=403)
        if request.method in ('POST', 'PUT', 'DELETE'):
            origin=request.headers.get('origin')
            # Mounted TBM still verifies the origin, never the URL path prefix.
            expected_origin=('https://' if not local else 'http://')+host
            if origin and origin!=expected_origin:
                return Response('Same-origin request required',status_code=403)
            if request.headers.get('x-tbm-token') != token:
                return Response('Session token required', status_code=403)
            try:length=int(request.headers.get('content-length','0'))
            except ValueError:return Response('Invalid Content-Length',status_code=400)
            if length > 150000:
                return Response('Input too large', status_code=413)
        result = await call_next(request)
        result.headers['Cache-Control'] = 'no-store'
        result.headers['X-Content-Type-Options'] = 'nosniff'
        result.headers['Referrer-Policy']='same-origin'
        result.headers['X-Frame-Options']='DENY'
        return result

    def matches(work):
        return work_tags(work)

    def selected(data):
        if not data.conditions_confirmed:
            raise HTTPException(422, '작업조건을 먼저 확인해 주세요.')
        if len(set(data.reference_ids)) != len(data.reference_ids):
            raise HTTPException(422, '중복 근거')
        tags = matches(data.work_text)
        rows = []
        for ref in data.reference_ids:
            row = catalog.get(ref)
            specific=row is not None and row['id'] in {r['id'] for r in retrieve(data.work_text,sources,limit=20)}
            general=row is not None and row['tag']=='TBM' and row['kind']=='진행기준'
            if not specific and not general:
                raise HTTPException(422, '검증한 작업별 점검표 또는 일반 TBM 진행 근거를 선택해 주세요.')
            rows.append(row)
        return rows

    def load_intake(intake_id):
        with engine.connect() as conn:
            raw=conn.execute(select(intake_table.c.snapshot).where(intake_table.c.id==intake_id)).scalar_one_or_none()
        if raw is None:raise HTTPException(404,'작업조건 대화를 찾을 수 없습니다. 다시 시작해 주세요.')
        return json.loads(raw)

    def draft(data):
        if data.intake_id:
            intake=load_intake(data.intake_id)
            if intake['status']!='ready' or intake['work_text']!=data.work_text:
                raise HTTPException(409,'추가 질문의 답변과 작업조건이 다릅니다. 변경한 조건으로 다시 확인해 주세요.')
        refs = selected(data)
        return dict(mode='official_extractive', model_generated=False,
            notice='공식 원문 발췌 초안입니다. 현장 적용성은 검토자가 확인해야 하며 교육 실시·조치 완료 기록이 아닙니다.',
            review_text='\n\n'.join(f"[{row['id']} / {row['page']}쪽]\n{row['text']}" for row in refs), references=refs)

    @api.get('/api/status')
    def status():
        with engine.connect() as conn:
            conn.execute(select(docs.c.id).limit(1))
        return dict(token=token, database=engine.dialect.name, documents=len({r['document_id'] for r in sources}), passages=len(sources), model=provider.model, prompt_version=PROMPT_VERSION,
            intake_prompt_version=INTAKE_VERSION,runtime_code_sha256=runtime_code_sha256,
            education_prompt_version=LESSON_VERSION,
            accident_catalog_status=accident_catalog_status, accident_records=len(accident_records),
            save_contract='tbm-generated-draft-476afab-v1',
            generation_mode='공식 원문 + 근거 연결 LLM 제안 + 사용자 편집', meeting_completed=False)

    @api.post('/api/conditions')
    @trace_stage("tbm.reference.input")
    async def conditions(data: Conditions):
        try:
            raw = await provider.json_chat(PROMPT, {'message': data.message, 'field_labels': LABELS}, Suggestions.model_json_schema())
            parsed = Suggestions.model_validate_json(raw)
            valid = [p.model_dump() for p in parsed.proposals if p.quote in data.message and p.field in LABELS]
            if len({p['field'] for p in valid}) != len(valid):
                raise ValueError('Repeated field')
        except Exception as exc:
            raise HTTPException(502, '모델 분류 실패. 원문을 작업조건 칸에 직접 확인·입력할 수 있습니다.') from exc
        return dict(proposals=valid, model=provider.model, prompt_version=PROMPT_VERSION, requires_confirmation=True)

    active_turns=set()
    def prior_reply(parent,answer_hash):
        with engine.connect() as conn:row=conn.execute(select(replies).where(replies.c.parent_id==parent)).mappings().first()
        if row:
            if row['answer_hash']!=answer_hash:raise HTTPException(409,'이미 답변한 질문입니다. 같은 항목에 다시 입력할 수 없습니다.')
            return json.loads(row['snapshot'])

    @api.post('/api/intake')
    @trace_stage("tbm.reference.input")
    async def intake(data:IntakeRequest):
        parent=data.turn_id or data.context_id
        answer_hash=fingerprint(normalized_answer(data.answer or ''))
        if parent:
            prior=prior_reply(parent,answer_hash)
            if prior:return prior
            if parent in active_turns:raise HTTPException(409,'이 답변을 처리 중입니다. 중복 전송하지 마세요.')
            active_turns.add(parent)
        try:return await intake_step(data,answer_hash)
        finally:
            if parent:active_turns.discard(parent)

    async def intake_step(data:IntakeRequest,answer_hash):
        ask_equipment_name=False
        if data.message is not None:
            if data.turn_id is not None or data.context_id is not None or data.answer is not None:raise HTTPException(422,'시작 입력과 답변은 구분해 주세요.')
            description=data.message
            answers=[]
            inference=None
        elif data.context_id is not None:
            if data.turn_id is not None or data.answer is None:raise HTTPException(422,'추가 확인 정보만 입력해 주세요.')
            previous=load_intake(data.context_id)
            if previous['status']!='ready':raise HTTPException(409,'진행 중인 질문에 먼저 답해 주세요.')
            if any(normalized_answer(row['answer'])==normalized_answer(data.answer) for row in previous['answers']):raise HTTPException(409,'이미 작성한 답변입니다. 새로운 작업 정보가 있을 때만 추가해 주세요.')
            description=previous['description']
            answers=unique_answers([*previous['answers'],{'field':'detail','question':'추가로 확인한 실제 작업정보','answer':data.answer,'question_origin':'user_additional_detail'}])
            inference=previous.get('equipment_inference')
        else:
            if data.turn_id is None or data.answer is None:raise HTTPException(422,'답변할 질문과 답변을 입력해 주세요.')
            previous=load_intake(data.turn_id)
            if previous['status']!='asking':raise HTTPException(409,'이미 확인이 끝난 대화입니다.')
            description=previous['description']
            answers=unique_answers([*previous['answers'],{'field':previous['field'],'question':previous['question'],
                'answer':data.answer,'question_origin':previous.get('question_origin')}])
            inference=previous.get('equipment_inference')
            if previous['field']=='equipment_confirmation' and inference:
                affirmative=bool(re.search('^(네|예|맞|yes|맞습니다)',data.answer,re.I)) or inference['candidate'] in equipment_tags(data.answer)
                negative=bool(re.search(r'아니|않|아닙|^no\b',data.answer,re.I))
                inference={**inference,'confirmed':affirmative and not negative}
            elif previous['field']=='equipment':
                definitions={row['tag']:row.get('equipment_definition') for row in sources if row['kind']=='자율점검'}
                try:inference=await guess_equipment(provider,data.answer,definitions)
                except Exception:inference=None
                ask_equipment_name=inference is None and needs_equipment_name(data.answer)
        field=missing_field(description,answers)
        if ask_equipment_name:field='equipment_name'
        question=None
        question_origin=None
        if inference and 'confirmed' not in inference:
            field='equipment_confirmation'
            question=f"설명하신 장비가 ‘{inference['candidate']}’일 가능성이 있습니다. 실제 사용하는 장비가 {inference['candidate']} 맞나요? 다른 장비라면 실제 이름을 알려주시겠어요?"
            question_origin='llm_hypothesis_confirmation'
        elif field:
            try:question,question_origin=await make_question(provider,field,description,answers)
            except Exception as exc:raise HTTPException(502,'추가 질문 생성에 실패했습니다. 답변은 보존되며 다시 시도할 수 있습니다.') from exc
        text=confirmed_text(description,answers).strip()
        if inference and inference.get('confirmed'):text+='\n사용자가 확인한 장비명: '+inference['candidate']
        value={'description':description,'answers':answers,'field':field,'question':question,
            'status':'asking' if field else 'ready','work_text':text,
            'model':provider.model,'prompt_version':INTAKE_VERSION,'requires_confirmation':True,
            'question_origin':question_origin,'equipment_inference':inference}
        turn_id=str(uuid.uuid4())
        response={**value,'turn_id':turn_id}
        try:
            with engine.begin() as conn:
                conn.execute(insert(intake_table).values(id=turn_id,snapshot=json.dumps(value,ensure_ascii=False)))
                if data.turn_id or data.context_id:conn.execute(insert(replies).values(parent_id=data.turn_id or data.context_id,answer_hash=answer_hash,snapshot=json.dumps(response,ensure_ascii=False)))
        except IntegrityError:
            if data.turn_id or data.context_id:
                prior=prior_reply(data.turn_id or data.context_id,answer_hash)
                if prior:return prior
            raise
        return response

    @api.post('/api/search')
    @trace_stage("tbm.reference.search")
    def search(data: Search):
        work=normalize_work_text(data.work_text)
        rows=retrieve(work,sources)
        specific=bool(rows)
        return dict(method='ranked_local_passage_retrieval_v2',results=rows,normalized_work_text=work,
            related_resources=related_resources(data.work_text),
            followup_question=None if specific else '옮기는 물품과 사용하는 도구, 들어 올리기·밀기 등 실제 작업방법을 구체적으로 알려주세요. 확인하지 못한 사항은 모른다고 답해 주세요.',
            general_guides=[{**r,'selectable':not specific} for r in sources if r['tag']=='TBM' and r['kind']=='진행기준'],
            insufficient=not specific,coverage='work_guidance' if specific else 'needs_evidence',
            notice='확인된 작업조건에 관련된 근거입니다. 현장 적용성·현행성은 담당자가 검토해야 합니다.')

    @api.get('/api/source-catalog')
    def source_catalog():
        return {'indexed_documents':len({r['document_id'] for r in sources}),'indexed_passages':len(sources),
                'acquisition':acquisition_inventory(sources),
                'resources':resource_catalog(),'notice':'원문 링크와 생성 허용 본문을 구분합니다. 링크만 있는 자료는 생성 근거로 자동 사용하지 않습니다.'}

    @api.post('/api/preview')
    @trace_stage("tbm.reference.preview")
    async def preview(data: Preview):
        content=draft(data)
        general_only=all(r['kind']=='진행기준' for r in content['references'])
        try:
            lesson=await asyncio.wait_for(compose_lesson(provider,data.work_text,content['references']),timeout=420)
        except asyncio.TimeoutError as exc:
            raise HTTPException(504,'교육자료 생성이 7분을 초과해 중단됐습니다. 저장하지 않았습니다. 선택한 원문 수를 줄여 다시 시도해 주세요.') from exc
        except Exception as exc:
            raise HTTPException(502,'교육 내용과 근거 연결을 검증하지 못했습니다. 저장하지 않았습니다. '+str(exc)[:1200]) from exc
        proposals=[{'item_id':'llm-card-'+str(i),'reference_id':c['reference_id'],'quote':c['quote']} for i,c in enumerate(lesson['cards'],1)]
        proposal_text=lesson_text(lesson)
        visual_assets=[{k:v for k,v in item.items() if k!='path'} for item in select_visuals(
            {'lesson':lesson,'input':{'work_text':data.work_text},'references':content['references']})]
        preview_id=str(uuid.uuid4())
        accident_cases=select_cases(data.work_text,accident_records)
        prepared={'context':fingerprint(data.model_dump(mode='json',exclude_none=True)),'proposals':proposals,'model':provider.model,
                  'lesson':lesson,'review_text':proposal_text,'visual_assets':visual_assets,
                  'references':content['references'],'references_sha256':fingerprint(content['references']),
                  'accident_cases':accident_cases}
        with engine.begin() as conn:
            conn.execute(insert(prepared_table).values(id=preview_id,snapshot=json.dumps(prepared,ensure_ascii=False)))
        return {**content,'preview_id':preview_id,'model_generated':True,'mode':'general_tbm_only' if general_only else 'grounded_llm_questions',
            'lesson':lesson,'education_ready':lesson['ready'],'visual_assets':visual_assets,'accident_cases':accident_cases,
            'review_basis':review_basis(content['references'],proposals),
            'review_text':proposal_text,'notice':'작업별 교육 근거가 부족합니다. 장비·작업 단계에 대한 추가 질문에 답하거나 검증된 작업자료를 보완해 주세요.' if not lesson['ready'] else '사고 상황·확인사항·작업방법·질문을 근거에 연결했습니다. 현장 담당자가 적용성을 검토한 뒤 사용하세요.'}

    def prior_result(conn, request_id, payload_hash):
        prior = conn.execute(select(revisions).where(revisions.c.request_id == request_id)).mappings().first()
        if prior:
            if prior['payload_hash'] != payload_hash:
                raise HTTPException(409, '같은 요청 번호의 내용이 변경됐습니다.')
            return json.loads(prior['snapshot'])
        return None

    @api.post('/api/documents')
    @trace_stage("tbm.reference.save")
    def save(data: Save):
        payload_hash = save_fingerprint(data)
        with engine.connect() as conn:
            prior = prior_result(conn, data.request_id, payload_hash)
            if prior is not None:
                return prior
        with engine.connect() as conn:
            raw_prepared=conn.execute(select(prepared_table.c.snapshot).where(prepared_table.c.id==data.preview_id)).scalar_one_or_none()
        prepared=json.loads(raw_prepared) if raw_prepared else None
        context=Preview(**{k:v for k,v in data.model_dump().items() if k in Preview.model_fields})
        if not prepared or prepared['context']!=fingerprint(context.model_dump(mode='json',exclude_none=True)):
            raise HTTPException(409,'초안 준비 이후 조건·근거가 바뀌었습니다. 초안을 다시 준비해 주세요.')
        references=prepared.get('references')
        if (not references or prepared.get('references_sha256')!=fingerprint(references)
                or [r['id'] for r in references]!=data.reference_ids):
            raise HTTPException(409,'생성 당시의 근거 기록을 확인할 수 없습니다. 초안을 다시 준비해 주세요.')
        # A newly acquired corpus must never replace the sources the user reviewed.
        content={'references':references}
        if prepared.get('lesson',{}).get('version')!=LESSON_VERSION:
            raise HTTPException(409,'교육 검증 기준이 갱신됐습니다. 초안을 다시 준비해 주세요.')
        # 476afab saves the server-prepared draft without a human review field.
        # Preserve that distinction; never synthesize reviewed=True or client text.
        generated_draft = not data.reviewed and not data.review_text
        if not data.reviewed and not generated_draft:
            raise HTTPException(422, '수정한 내용은 검토 확인 후 저장해 주세요.')
        if generated_draft and not (prepared.get('lesson') or {}).get('ready'):
            raise HTTPException(422, '생성 검증을 통과한 초안만 보관할 수 있습니다.')
        review_text = prepared.get('review_text','') if generated_draft else data.review_text
        if not isinstance(review_text,str) or not review_text.strip() or len(review_text)>10000:
            raise HTTPException(422, '저장할 교육 내용이 없습니다. 초안을 다시 준비해 주세요.')
        # Validate the exact reviewed text before persisting/exporting.
        from app.tbm_export import wrapped_lines
        try:
            wrapped_lines(review_text)
            wrapped_lines(data.title)
        except Exception as exc:
            raise HTTPException(422, '출력할 문자를 확인해 주세요.') from exc
        payload_hash = save_fingerprint(data)
        document_id = data.document_id or str(uuid.uuid4())
        try:
            with engine.begin() as conn:
                prior = prior_result(conn, data.request_id, payload_hash)
                if prior is not None:
                    return prior
                if data.document_id:
                    changed = conn.execute(update(docs).where(docs.c.id == document_id, docs.c.version == data.expected_version).values(version=data.expected_version+1))
                    if changed.rowcount != 1:
                        raise HTTPException(409, '다른 버전이 저장됐습니다. 다시 열어 확인해 주세요.')
                else:
                    if data.expected_version != 0:
                        raise HTTPException(409, '새 문서의 버전은 0이어야 합니다.')
                    conn.execute(insert(docs).values(id=document_id, version=1))
                version = data.expected_version + 1
                snapshot = dict(tbm_id=document_id, version=version, input={'title':data.title, 'work_date':str(data.work_date), 'work_text':data.work_text},
                    education={'mode':'generated_draft' if generated_draft else 'user_edited', 'model_generated':True, 'context_sha256':fingerprint(content['references']), 'sections':[
                        {'title':'확인한 작업조건', 'text':data.work_text, 'kind':'user_input', 'reference_ids':[]},
                        {'title':'생성된 TBM 교육 초안' if generated_draft else '검토한 TBM 교육 내용', 'text':review_text, 'kind':'review_note', 'reference_ids':data.reference_ids},
                        *[{'title':'공식 원문 · '+r['tag'], 'text':r['text']+'\n\n출처: '+r['source_url']+'\nPDF '+str(r['page'])+'쪽 | '+r['license']+'\n'+r['limitation'], 'kind':'reference', 'reference_ids':[r['id']]} for r in content['references']]
                    ]}, references=content['references'], reviewed=data.reviewed,
                    review_status='not_reviewed' if generated_draft else 'client_confirmed', meeting_completed=False,
                    prompt_version=PROMPT_VERSION, source_mode='general_tbm_only' if all(r['kind']=='진행기준' for r in content['references']) else 'grounded_llm_questions',
                    model_proposals=prepared['proposals'], model=prepared['model'], preview_id=data.preview_id,
                    review_basis=review_basis(content['references'],prepared['proposals']),
                    lesson=prepared.get('lesson'), visual_assets=prepared.get('visual_assets'), original_review_text=prepared.get('review_text'),
                    accident_cases=prepared.get('accident_cases',[]),
                    education_prompt_version=(prepared.get('lesson') or {}).get('version',LESSON_VERSION),temperature=0,
                    intake_id=data.intake_id,intake=load_intake(data.intake_id) if data.intake_id else None)
                if data.measurement_context is not None:
                    snapshot['measurement_context']=data.measurement_context.model_dump()
                now = datetime.now(timezone.utc).replace(tzinfo=None)
                has_state = conn.execute(select(state.c.document_id).where(state.c.document_id == document_id)).scalar_one_or_none()
                if has_state:
                    conn.execute(update(state).where(state.c.document_id == document_id).values(last_saved_at=now))
                else:
                    conn.execute(insert(state).values(document_id=document_id,
                        created_at=now if not data.document_id else None, last_saved_at=now))
                conn.execute(insert(revisions).values(id=document_id, version=version, request_id=data.request_id, payload_hash=payload_hash, snapshot=json.dumps(snapshot, ensure_ascii=False)))
            return snapshot
        except HTTPException as exc:
            if exc.status_code == 409:
                with engine.connect() as conn:
                    prior = prior_result(conn, data.request_id, payload_hash)
                    if prior is not None:
                        return prior
            raise
        except IntegrityError as exc:
            with engine.connect() as conn:
                prior = prior_result(conn, data.request_id, payload_hash)
                if prior is not None:
                    return prior
            raise HTTPException(409, '중복 저장 요청입니다. 문서를 다시 조회해 주세요.') from exc

    def stamp(value):
        return value.isoformat(timespec='microseconds')+'Z' if value else None

    @api.get('/api/documents')
    def listing(response: Response, limit: int = Query(100, ge=1, le=100),
                offset: int = Query(0, ge=0), archived: bool = False):
        joined = docs.join(revisions, (docs.c.id == revisions.c.id) & (docs.c.version == revisions.c.version)).outerjoin(
            state, docs.c.id == state.c.document_id)
        condition = state.c.archived_at.is_not(None) if archived else state.c.archived_at.is_(None)
        with engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(joined).where(condition)).scalar_one()
            rows = conn.execute(select(docs.c.id, docs.c.version, revisions.c.snapshot,
                state.c.created_at, state.c.last_saved_at, state.c.archived_at).select_from(joined).where(condition)
                .order_by(state.c.last_saved_at.desc(), docs.c.id).offset(offset).limit(limit)).mappings().all()
        response.headers['X-Total-Count'] = str(total)
        response.headers['X-Has-More'] = str(offset+len(rows) < total).lower()
        if offset+len(rows) < total:
            response.headers['X-Next-Offset'] = str(offset+len(rows))
        return [dict(id=r['id'], version=r['version'], title=json.loads(r['snapshot'])['input']['title'],
            created_at=stamp(r['created_at']), last_saved_at=stamp(r['last_saved_at']),
            archived_at=stamp(r['archived_at'])) for r in rows]

    def set_archived(document_id, data, archived):
        with engine.begin() as conn:
            version = conn.execute(select(docs.c.version).where(docs.c.id == document_id).with_for_update()).scalar_one_or_none()
            if version is None:
                raise HTTPException(404, '저장된 문서가 없습니다.')
            if version != data.expected_version:
                raise HTTPException(409, '다른 버전이 저장됐습니다. 다시 열어 확인해 주세요.')
            row = conn.execute(select(state).where(state.c.document_id == document_id)).mappings().first()
            archived_at = ((row['archived_at'] if row else None) or datetime.now(timezone.utc).replace(tzinfo=None)) if archived else None
            if row:
                conn.execute(update(state).where(state.c.document_id == document_id).values(archived_at=archived_at))
            else:
                conn.execute(insert(state).values(document_id=document_id, archived_at=archived_at))
        return dict(id=document_id, version=version, archived_at=stamp(archived_at))

    @api.post('/api/documents/{document_id}/archive')
    def archive(document_id: str, data: Archive):
        return set_archived(document_id, data, True)

    @api.post('/api/documents/{document_id}/restore')
    def restore(document_id: str, data: Archive):
        return set_archived(document_id, data, False)

    def load(document_id, version):
        with engine.connect() as conn:
            if version is None:
                version = conn.execute(select(docs.c.version).where(docs.c.id == document_id)).scalar_one_or_none()
            row = conn.execute(select(revisions.c.snapshot).where(revisions.c.id == document_id, revisions.c.version == version)).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, '저장된 문서·버전이 없습니다.')
        return json.loads(row)

    @api.get('/api/documents/{document_id}')
    def get_document(document_id: str, version: int | None = None):
        return load(document_id, version)

    @api.get('/api/documents/{document_id}/measurement-context')
    def measurement_context(document_id: str, version: int = Query(ge=1)):
        saved=load(document_id,version)
        return {'contract_version':'tbm-reference-measurement-v1',
                'reviewed':bool(saved.get('reviewed')),
                'review_status':saved.get('review_status','client_confirmed' if saved.get('reviewed') else 'not_reviewed'),
                'tbm_id':saved['tbm_id'],'tbm_version':saved['version'],
                'measurement_context':saved.get('measurement_context'),
                'linkage_basis':'client_reported_at_save',
                'revision_exists_verified':True,'actor_ownership_verified':False,
                'training_performed_verified':False,'approval_verified':False,
                'preparation_activity_seconds':None,'quality_passed':None}

    @api.get('/api/visuals/{key}.png')
    def visual(key: str):
        manifest=json.loads((ASSETS/'rights.json').read_text(encoding='utf-8'))
        allowed={Path(row['file']).stem for row in manifest['assets']}
        if key not in allowed:raise HTTPException(404,'등록된 도식이 없습니다.')
        return FileResponse(ASSETS/(key+'.png'),media_type='image/png')

    @api.get('/api/documents/{document_id}/export.pptx')
    def export(document_id: str, version: int):
        snapshot = load(document_id, version)
        if snapshot.get('lesson') and not snapshot['lesson']['ready']:
            raise HTTPException(422,'작업별 교육 내용의 근거를 먼저 보완해 주세요. 미완성 안내문을 교육자료로 출력하지 않습니다.')
        export_snapshot={**snapshot,'education':{**snapshot['education']}}
        lesson=snapshot.get('lesson')
        if lesson and lesson.get('generation')=='llm_grounded_composition':
            try:
                composition=Composition(cards=[Card(**{key:card[key] for key in Card.model_fields}) for card in lesson['cards']],
                                        missing_information=lesson.get('missing_information',[]))
                validate_composition(composition,snapshot['input']['work_text'],snapshot['references'])
            except (ValueError,KeyError,TypeError) as exc:
                raise HTTPException(422,'저장된 교육안이 현재 근거 검증을 통과하지 못했습니다. 새 초안을 준비해 주세요. '+str(exc)[:300]) from exc
        if lesson:
            reviewed=next(s['text'] for s in snapshot['education']['sections'] if s['kind']=='review_note')
            export_snapshot['education']['sections']=[snapshot['education']['sections'][0],
                *(lesson['sections'] if reviewed==snapshot.get('original_review_text') else
                  [{'title':'담당자 검토·편집 내용', 'text':reviewed,'kind':'review_note','reference_ids':[r['id'] for r in snapshot['references']]}]),
                {'title':'근거 원문과 적용 범위','text':'\n\n'.join(
                    f"[{r['id']}] {r['title']} / {r['page']}쪽\n{r['source_url']}\n{r['limitation']}" for r in snapshot['references']),
                 'kind':'reference','reference_ids':[r['id'] for r in snapshot['references']]}]
            if not lesson['ready']:export_snapshot['input']={**snapshot['input'],'title':'[교육자료 작성 보류] '+snapshot['input']['title']}
        use_field_layout=bool(lesson and lesson['ready'] and reviewed==snapshot.get('original_review_text'))
        raw = build_field_pptx(snapshot) if use_field_layout else build_tbm_pptx(export_snapshot)
        from pptx import Presentation
        deck = Presentation(io.BytesIO(raw))
        if not use_field_layout:link_reference_footers(deck,snapshot['references'])
        if not use_field_layout:
            from .ppt_layout import append_accident_slides
            append_accident_slides(deck,snapshot)
        provenance = json.dumps({'document_id':document_id, 'version':version, 'references':snapshot['references'],
            'model_proposals':snapshot.get('model_proposals'), 'education_prompt_version':snapshot.get('education_prompt_version'),
            'review_basis':snapshot.get('review_basis'),
            'lesson':lesson,'accident_cases':snapshot.get('accident_cases',[]),
            'layout_version':LAYOUT_VERSION if use_field_layout else 'legacy-reviewed-text-source-links-v1',
            'model':snapshot.get('model'), 'intake':snapshot.get('intake'), 'meeting_completed':False}, ensure_ascii=False)
        for slide in deck.slides:
            slide.notes_slide.notes_text_frame.text += '\n출처 스냅샷\n'+provenance
            from pptx.util import Inches,Pt
            for shape in slide.shapes:
                if shape.has_text_frame and abs(shape.top-Inches(1.5))<10:
                    for paragraph in shape.text_frame.paragraphs:
                        paragraph.font.size=Pt(16)
                        paragraph.space_after=Pt(0)
                        for run in paragraph.runs:run.font.size=Pt(16)
        stream = io.BytesIO()
        deck.save(stream)
        return Response(stream.getvalue(), media_type=MIME_TYPE,
            headers={'Content-Disposition':f'attachment; filename="tbm-{document_id}-v{version}.pptx"'})

    frontend=Path(__file__).resolve().parents[2]/'frontend'
    api.mount('/assets', StaticFiles(directory=frontend), name='assets')
    @api.get('/')
    def index():
        return FileResponse(frontend/'index.html')
    api.state.engine = engine
    return api

def factory():
    return create_app()
