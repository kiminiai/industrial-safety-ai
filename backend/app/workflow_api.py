from .service_permissions import service_admin
"""Explicit human document workflow; original assessment revisions stay immutable."""
import hashlib
import json
import re
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, Header, Query, Response
from pydantic import Field
from sqlalchemy import insert, select, update, func
from sqlalchemy.exc import IntegrityError,OperationalError

from .access_store import users, work_items, work_events
from .errors import DomainError
from .models import StrictModel

ID=Annotated[str,Field(min_length=1,max_length=120,pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')]
Text=Annotated[str,Field(min_length=1,max_length=3000)]
Epoch=Annotated[int,Field(strict=True,ge=0,le=4102444800)]


class NewRequest(StrictModel):
    site_id: ID
    title: Annotated[str,Field(min_length=1,max_length=300)]
    assignee_user_id: ID
    due_at: Epoch
    instructions: Text
    measurement_group: Literal['verification','internal-roleplay','field','unclassified'] = 'unclassified'


class RequestCommand(StrictModel):
    expected_version: Annotated[int,Field(strict=True,ge=1)]
    operation: Literal['submit','request_changes','approve','cancel','amend','reopen']
    assessment_id: ID | None = None
    assessment_version: Annotated[int,Field(strict=True,ge=1)] | None = None
    note: Annotated[str,Field(max_length=3000)] = ''
    due_at: Epoch | None = None
    assignee_user_id: ID | None = None


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def require_admin(user):
    if not service_admin(user):raise DomainError('FORBIDDEN','관리자 권한이 필요합니다.',403)


def authorized(document,user):
    if not service_admin(user) and document['assignee_user_id']!=user['user_id']:
        raise DomainError('FORBIDDEN','배정된 업무만 조회할 수 있습니다.',403)


def active_user(c,uid):
    row=c.execute(select(users.c.user_id).where(users.c.user_id==uid,users.c.active==1).with_for_update()).first()
    if not row:raise DomainError('INVALID_ASSIGNEE','활성 사용자에게 배정해 주세요.',422)


def command(store,user,key,kind,work_id,body,change):
    # Each failed transaction is rolled back before retrying. Concurrent
    # reassignment and submission may lock actor/assignee rows in opposite order.
    for attempt in range(3):
        try:return _command(store,user,key,kind,work_id,body,change)
        except OperationalError as exc:
            code=getattr(exc.orig,'args',())[0] if getattr(exc.orig,'args',()) else None
            if code not in (1205,1213):raise
            if attempt==2:raise DomainError('WORKFLOW_BUSY','동일 요청 키로 다시 시도해 주세요.',409) from None


def _command(store,user,key,kind,work_id,body,change):
    if not key or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',key):
        raise DomainError('IDEMPOTENCY_KEY_REQUIRED','동일 동작에는 같은 요청 키를 사용하세요.',422)
    digest=hashlib.sha256(canonical({'kind':kind,'id':work_id,'body':body}).encode()).hexdigest()
    with store.transaction() as c:
        current=c.execute(select(users).where(users.c.user_id==user['user_id']).with_for_update()).mappings().first()
        if current is None or not current['active'] or current['role']!=user['role']:
            raise DomainError('FORBIDDEN','현재 권한으로 업무를 변경할 수 없습니다.',403)
        prior=c.execute(select(work_events).where(work_events.c.user_id==user['user_id'],work_events.c.request_key==key)).mappings().first()
        if prior:
            if prior['request_hash']!=digest:raise DomainError('IDEMPOTENCY_CONFLICT','다른 내용에 요청 키를 재사용할 수 없습니다.',409)
            return json.loads(prior['response_json'])
        row=None
        if work_id is not None:
            row=c.execute(select(work_items).where(work_items.c.kind==kind,work_items.c.work_id==work_id).with_for_update()).mappings().first()
            if row is None:raise DomainError('NOT_FOUND','요청한 업무가 없습니다.',404)
        old=json.loads(row['payload_json']) if row else None
        stamp=int(store.clock());result=change(c,old,stamp)
        result.update(kind=kind,work_id=work_id or str(uuid4()),version=(row['version']+1 if row else 1),updated_at=stamp)
        result['approval_meaning']='human_document_review_not_safety_or_legal_certification'
        raw=canonical(result)
        unique_reference = (result.get('assessment_id') if kind == 'assessment_request' else
                            result.get('unique_reference') if kind == 'review_observation' else None)
        if row:
            c.execute(update(work_items).where(work_items.c.kind==kind,work_items.c.work_id==work_id)
                .values(version=result['version'],payload_json=raw,updated_at=stamp,
                        state=result['state'],assignee_user_id=result.get('assignee_user_id'),
                        request_assessment_id=unique_reference))
        else:
            c.execute(insert(work_items).values(kind=kind,work_id=result['work_id'],version=1,payload_json=raw,
                created_by=user['user_id'],updated_at=stamp,state=result['state'],assignee_user_id=result.get('assignee_user_id'),
                request_assessment_id=unique_reference))
        c.execute(insert(work_events).values(user_id=user['user_id'],request_key=key,request_hash=digest,
            kind=kind,work_id=result['work_id'],version=result['version'],operation=body.get('operation','create'),
            received_at=stamp,response_json=raw))
        return result


def install_routes(api,available,actor,admin,repo):
    def get(kind,work_id,user):
        with available().engine.connect() as c:
            row=c.execute(select(work_items.c.payload_json).where(work_items.c.kind==kind,work_items.c.work_id==work_id)).first()
        if not row:raise DomainError('NOT_FOUND','요청한 업무가 없습니다.',404)
        value=json.loads(row[0]);authorized(value,user);return value

    @api.post('/assessment-requests',status_code=201)
    def create(data:NewRequest,response:Response,user=Depends(admin),key:str|None=Header(None,alias='Idempotency-Key')):
        repo.require_site(data.site_id)
        def change(c,old,stamp):
            active_user(c,data.assignee_user_id)
            return {**data.model_dump(),'state':'requested','created_by':user['user_id'],'created_at':stamp,
                    'first_submitted_at':None,'approved_at':None,'assessment_id':None,'assessment_version':None,
                    'submission_count':0,'rework_count':0,'last_actor':user['user_id'],'last_note':''}
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,'assessment_request',None,data.model_dump(),change)

    @api.get('/assessment-requests')
    def listing(response:Response,user=Depends(actor),
                state:Literal['requested','submitted','changes_requested','approved','cancelled']|None=None,
                limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        query=select(work_items).where(work_items.c.kind=='assessment_request')
        if not service_admin(user):query=query.where(work_items.c.assignee_user_id==user['user_id'])
        if state is not None:query=query.where(work_items.c.state==state)
        with available().engine.connect() as c:
            rows=c.execute(query.order_by(work_items.c.updated_at.desc(),work_items.c.work_id).limit(limit+1).offset(offset)).mappings().all()
        response.headers['Cache-Control']='no-store'
        return {'items':[json.loads(r['payload_json']) for r in rows[:limit]],'has_more':len(rows)>limit}

    @api.get('/assessment-requests/{work_id}/request-form.txt')
    def form(work_id:str,user=Depends(actor)):
        from datetime import datetime,timezone
        doc=get('assessment_request',work_id,user)
        text='\n'.join(['위험성평가 작성 요청서',f"요청 번호: {doc['work_id']}",f"요청 버전: {doc['version']}",
            f"현장 ID: {doc['site_id']}",f"제목: {doc['title']}",f"작성 담당자 ID: {doc['assignee_user_id']}",
            '제출 기한(UTC): '+datetime.fromtimestamp(doc['due_at'],timezone.utc).isoformat(),
            '요청 사항:',doc['instructions']])
        return Response(text,media_type='text/plain; charset=utf-8',headers={'Cache-Control':'no-store',
            'Content-Disposition':'attachment; filename="assessment-request.txt"'})

    @api.get('/assessment-requests/{work_id}')
    def detail(work_id:str,response:Response,user=Depends(actor)):
        response.headers['Cache-Control']='no-store';return get('assessment_request',work_id,user)

    @api.post('/assessment-requests/{work_id}/transitions')
    def transition(work_id:str,data:RequestCommand,response:Response,user=Depends(actor),key:str|None=Header(None,alias='Idempotency-Key')):
        # Resolve immutable submitted data without altering the author's document.
        revision=None
        if data.operation=='submit':
            if data.assessment_id is None or data.assessment_version is None:
                raise DomainError('REVISION_REQUIRED','제출할 저장 평가표 ID·버전이 필요합니다.',422)
            revision=repo.revision(data.assessment_id,data.assessment_version)
        elif data.assessment_id is not None or data.assessment_version is not None:
            raise DomainError('INVALID_TRANSITION','제출 이외 동작에서 제출 버전을 바꿀 수 없습니다.',422)
        if data.operation!='amend' and (data.due_at is not None or data.assignee_user_id is not None):
            raise DomainError('INVALID_TRANSITION','기한·담당자 변경은 amend를 사용하세요.',422)
        def change(c,old,stamp):
            authorized(old,user)
            if old['version']!=data.expected_version:raise DomainError('VERSION_CONFLICT','최신 업무 버전을 확인하세요.',409)
            result=dict(old);state=old['state'];op=data.operation
            if op=='submit':
                if user['user_id']!=old['assignee_user_id']:raise DomainError('FORBIDDEN','배정된 작성자만 제출할 수 있습니다.',403)
                if state not in ('requested','changes_requested'):raise DomainError('INVALID_TRANSITION','지금은 제출할 수 없습니다.',409)
                if revision['site_id']!=old['site_id'] or revision['document_state']!='saved':
                    raise DomainError('INVALID_SUBMISSION','같은 현장의 저장본을 제출해 주세요.',422)
                if old.get('assessment_id') is not None and old['assessment_id']!=data.assessment_id:
                    raise DomainError('INVALID_SUBMISSION','재제출은 같은 평가표의 새 버전으로 진행해 주세요.',422)
                existing=c.execute(select(work_items.c.work_id).where(work_items.c.kind=='assessment_request',
                    work_items.c.request_assessment_id==data.assessment_id,work_items.c.work_id!=work_id)).first()
                if existing:raise DomainError('ASSESSMENT_ALREADY_LINKED','해당 평가표는 다른 작성 요청에 연결돼 있습니다.',409)
                result.update(state='submitted',assessment_id=data.assessment_id,assessment_version=data.assessment_version,
                    first_submitted_at=old['first_submitted_at'] if old['first_submitted_at'] is not None else stamp,
                    submission_count=old['submission_count']+1)
            elif op in ('approve','request_changes'):
                require_admin(user)
                if user['user_id']==old['assignee_user_id']:raise DomainError('SELF_REVIEW_FORBIDDEN','작성자와 검토자는 분리해야 합니다.',403)
                if state!='submitted':raise DomainError('INVALID_TRANSITION','제출된 버전을 검토해 주세요.',409)
                if op=='request_changes' and not data.note.strip():raise DomainError('NOTE_REQUIRED','보완 사유가 필요합니다.',422)
                result.update(state='approved' if op=='approve' else 'changes_requested',reviewer_user_id=user['user_id'])
                if op=='approve':result['approved_at']=stamp
                else:result['rework_count']=old['rework_count']+1
            elif op=='cancel':
                require_admin(user)
                if state in ('approved','cancelled'):raise DomainError('INVALID_TRANSITION','종료된 기록은 변경하지 않습니다.',409)
                if not data.note.strip():raise DomainError('NOTE_REQUIRED','취소 사유가 필요합니다.',422)
                result['state']='cancelled'
            elif op=='reopen':
                require_admin(user)
                if state!='approved':raise DomainError('INVALID_TRANSITION','승인된 업무만 다시 검토하도록 요청할 수 있습니다.',409)
                if not data.note.strip():raise DomainError('NOTE_REQUIRED','재검토 사유가 필요합니다.',422)
                result.update(state='changes_requested',approved_at=None,rework_count=old['rework_count']+1)
            else:
                require_admin(user)
                if state not in ('requested','changes_requested'):raise DomainError('INVALID_TRANSITION','제출 전 요청만 수정할 수 있습니다.',409)
                if not data.note.strip() or (data.due_at is None and data.assignee_user_id is None):
                    raise DomainError('NOTE_REQUIRED','변경 내용과 사유가 필요합니다.',422)
                if data.assignee_user_id is not None:
                    active_user(c,data.assignee_user_id);result['assignee_user_id']=data.assignee_user_id
                if data.due_at is not None:result['due_at']=data.due_at
            result.update(last_actor=user['user_id'],last_note=data.note)
            return result
        response.headers['Cache-Control']='no-store'
        try:
            return command(available(),user,key,'assessment_request',work_id,data.model_dump(),change)
        except IntegrityError as exc:
            message=str(exc.orig)
            if 'uq_work_request_assessment' in message or 'service_work_items.kind, service_work_items.request_assessment_id' in message:
                raise DomainError('ASSESSMENT_ALREADY_LINKED','해당 평가표가 다른 작성 요청에 연결됐습니다.',409) from None
            raise

    @api.get('/admin/workflow/assessment-metrics')
    def metrics(response:Response,as_of:int|None=Query(None,ge=0),
                measurement_group:Literal['verification','internal-roleplay','field','unclassified']='unclassified',
                request_id:str|None=Query(None,min_length=1,max_length=64),user=Depends(admin)):
        from .kpi_measurement import MeasurementPacket,Workflow,calculate
        store=available();cutoff=int(store.clock()) if as_of is None else as_of
        if cutoff>int(store.clock()):raise DomainError('INVALID_RANGE','미래 시점의 이력을 계산하지 않습니다.',422)
        latest_query=select(work_events.c.kind,work_events.c.work_id,func.max(work_events.c.version).label('version')).where(
            work_events.c.kind=='assessment_request',work_events.c.received_at<=cutoff)
        if request_id is not None:latest_query=latest_query.where(work_events.c.work_id==request_id)
        latest=latest_query.group_by(work_events.c.kind,work_events.c.work_id).subquery()
        with store.engine.connect() as c:
            rows=c.execute(select(work_events.c.response_json).join(latest,
                (work_events.c.kind==latest.c.kind)&(work_events.c.work_id==latest.c.work_id)&
                (work_events.c.version==latest.c.version)).limit(2001)).all()
        if len(rows)>2000:raise DomainError('WORKFLOW_METRICS_TOO_LARGE','최대 2,000개 요청의 측정 범위입니다.',422)
        documents=[json.loads(r[0]) for r in rows]
        documents=[d for d in documents if d.get('measurement_group','unclassified')==measurement_group]
        from .review_activity import activity_for_requests
        with store.engine.connect() as c:
            activity, measured_reviews = activity_for_requests(c, documents, cutoff)
        workflows=[Workflow(assessment_id=d['assessment_id'],evidence_id=d['work_id'],
            submitted_at=d['first_submitted_at'],approved_at=d['approved_at'],rework_requests=d['rework_count'],
            review_completed=d['state']=='approved', review_activity_seconds=activity.get(d['work_id']))
            for d in documents if d['first_submitted_at'] is not None]
        packet=MeasurementPacket(protocol_version='server-document-workflow-v1',cohort=measurement_group,as_of=cutoff,workflows=workflows)
        result=calculate(packet)
        response.headers['Cache-Control']='no-store'
        return {'as_of':cutoff,'measurement_group':measurement_group,'request_id':request_id,
            'request_count':len(documents),'submitted_assessment_count':len(workflows),
            'results':[r for r in result['results'] if r['id'] in (6,7,8)],
            'basis':'server_recorded_human_document_transitions','historical_snapshot':True,
            'real_world_participation_verified':False,'review_activity_collected':measured_reviews>0,
            'review_activity_basis':'reported_observations_not_independently_verified',
            'review_activity_contract':'review-observation-v1',
            'fully_observed_review_count':measured_reviews,
            'notice':'검토시간은 승인된 평가 건의 모든 검토 회차 관찰이 있어야 계산합니다. 대기·비활동은 제외하며 미관측은 0초로 대체하지 않습니다.'}

    @api.get('/assessment-requests/{work_id}/history')
    def history(work_id:str,response:Response,user=Depends(actor),after_version:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
        get('assessment_request',work_id,user)
        with available().engine.connect() as c:
            rows=c.execute(select(work_events).where(work_events.c.kind=='assessment_request',work_events.c.work_id==work_id,
                work_events.c.version>after_version).order_by(work_events.c.version).limit(limit+1)).mappings().all()
        response.headers['Cache-Control']='no-store'
        return {'items':[{'version':r['version'],'operation':r['operation'],'actor_user_id':r['user_id'],
                         'received_at':r['received_at'],'snapshot':json.loads(r['response_json'])} for r in rows[:limit]],
                'next_after_version':rows[limit-1]['version'] if len(rows)>limit else None}
