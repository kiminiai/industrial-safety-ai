from .service_permissions import service_admin
"""Human-reported corrective actions; reporting never implies confirmation."""
import json
from typing import Annotated,Literal
from fastapi import Depends,Header,Query,Response
from pydantic import Field
from sqlalchemy import select,func
from .access_store import work_items,work_events
from .errors import DomainError
from .models import StrictModel
from .workflow_api import ID,Text,Epoch,command,authorized,active_user,require_admin

KIND='corrective_action'

class NewAction(StrictModel):
    approved_request_id: ID
    title: Annotated[str,Field(min_length=1,max_length=300)]
    instructions: Text
    assignee_user_id: ID
    due_at: Epoch

class ActionCommand(StrictModel):
    expected_version: Annotated[int,Field(strict=True,ge=1)]
    operation: Literal['report','confirm','return','display_overdue','check_overdue','amend']
    note: Annotated[str,Field(max_length=3000)]=''
    evidence_refs: Annotated[list[ID],Field(max_length=20)]=Field(default_factory=list)
    due_at: Epoch|None=None
    assignee_user_id: ID|None=None

def install_routes(api,available,actor,admin):
    def get(work_id,user):
        with available().engine.connect() as c:
            row=c.execute(select(work_items.c.payload_json).where(work_items.c.kind==KIND,work_items.c.work_id==work_id)).first()
        if not row:raise DomainError('NOT_FOUND','개선조치가 없습니다.',404)
        doc=json.loads(row[0]);authorized(doc,user);return doc

    @api.post('/corrective-actions',status_code=201)
    def create(data:NewAction,response:Response,user=Depends(admin),key:str|None=Header(None,alias='Idempotency-Key')):
        def change(c,old,stamp):
            source=c.execute(select(work_items.c.payload_json).where(work_items.c.kind=='assessment_request',
                work_items.c.work_id==data.approved_request_id).with_for_update()).first()
            if not source:raise DomainError('NOT_FOUND','승인 요청이 없습니다.',404)
            source=json.loads(source[0])
            if source['state']!='approved':raise DomainError('APPROVAL_REQUIRED','사람이 승인한 평가표에 연결해 주세요.',409)
            active_user(c,data.assignee_user_id)
            return {**data.model_dump(),'state':'assigned','created_at':stamp,'created_by':user['user_id'],
                'assessment_id':source['assessment_id'],'assessment_version':source['assessment_version'],
                'approved_request_version':source['version'],'measurement_group':source['measurement_group'],
                'reported_at':None,'confirmed_at':None,'first_displayed_at':None,'first_checked_at':None,
                'evidence_refs':[],'report_count':0,'return_count':0,'last_note':'','last_actor':user['user_id']}
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,None,data.model_dump(),change)

    @api.get('/corrective-actions')
    def listing(response:Response,user=Depends(actor),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        q=select(work_items.c.payload_json).where(work_items.c.kind==KIND)
        if not service_admin(user):q=q.where(work_items.c.assignee_user_id==user['user_id'])
        with available().engine.connect() as c:
            rows=c.execute(q.order_by(work_items.c.updated_at.desc(),work_items.c.work_id).limit(limit+1).offset(offset)).all()
        response.headers['Cache-Control']='no-store'
        return {'items':[json.loads(r[0]) for r in rows[:limit]],'has_more':len(rows)>limit,
                'read_is_not_overdue_display_or_human_check':True}

    @api.get('/corrective-actions/{work_id}')
    def detail(work_id:str,response:Response,user=Depends(actor)):
        response.headers['Cache-Control']='no-store';return get(work_id,user)

    @api.post('/corrective-actions/{work_id}/transitions')
    def transition(work_id:str,data:ActionCommand,response:Response,user=Depends(actor),key:str|None=Header(None,alias='Idempotency-Key')):
        if data.operation!='amend' and (data.due_at is not None or data.assignee_user_id is not None):
            raise DomainError('INVALID_TRANSITION','기한·담당자 변경은 amend를 사용하세요.',422)
        if data.operation!='report' and data.evidence_refs:
            raise DomainError('INVALID_TRANSITION','증빙 참조 변경은 수행 보고에서만 가능합니다.',422)
        if len(data.evidence_refs)!=len(set(data.evidence_refs)):
            raise DomainError('DUPLICATE_EVIDENCE','증빙 참조가 중복됐습니다.',422)
        def change(c,old,stamp):
            authorized(old,user)
            if old['version']!=data.expected_version:raise DomainError('VERSION_CONFLICT','최신 조치 버전을 확인하세요.',409)
            d=dict(old);op=data.operation
            if old['state']=='confirmed':raise DomainError('INVALID_TRANSITION','최종 확인된 기록은 변경하지 않습니다.',409)
            if op=='report':
                if user['user_id']!=old['assignee_user_id']:raise DomainError('FORBIDDEN','배정된 담당자만 수행 보고할 수 있습니다.',403)
                if old['state'] not in ('assigned','returned'):raise DomainError('INVALID_TRANSITION','이미 보고된 조치입니다.',409)
                if not data.note.strip() or not data.evidence_refs:raise DomainError('EVIDENCE_REQUIRED','수행 내용과 증빙 참조가 필요합니다.',422)
                d.update(state='reported',reported_at=stamp,report_count=old['report_count']+1,evidence_refs=data.evidence_refs)
            elif op in ('confirm','return'):
                require_admin(user)
                if user['user_id']==old['assignee_user_id']:raise DomainError('SELF_REVIEW_FORBIDDEN','수행자와 최종 확인자는 분리해야 합니다.',403)
                if old['state']!='reported':raise DomainError('INVALID_TRANSITION','수행 보고가 먼저 필요합니다.',409)
                if not data.note.strip():raise DomainError('NOTE_REQUIRED','최종 확인 또는 보완 사유가 필요합니다.',422)
                if op=='confirm':d.update(state='confirmed',confirmed_at=stamp,confirmed_by=user['user_id'])
                else:d.update(state='returned',reported_at=None,return_count=old['return_count']+1)
            elif op in ('display_overdue','check_overdue'):
                require_admin(user)
                if stamp<=old['due_at']:raise DomainError('NOT_OVERDUE','기한이 지난 조치만 기록할 수 있습니다.',409)
                field='first_displayed_at' if op=='display_overdue' else 'first_checked_at'
                if old[field] is not None:raise DomainError('ALREADY_OBSERVED','최초 관찰 시각은 변경하지 않습니다.',409)
                if op=='check_overdue' and not data.note.strip():raise DomainError('NOTE_REQUIRED','사람이 확인한 내용을 남겨 주세요.',422)
                d[field]=stamp
                d[field.replace('_at','_by')]=user['user_id']
            else:
                require_admin(user)
                if old['state'] not in ('assigned','returned'):raise DomainError('INVALID_TRANSITION','미보고 조치만 변경할 수 있습니다.',409)
                if not data.note.strip() or (data.due_at is None and data.assignee_user_id is None):
                    raise DomainError('NOTE_REQUIRED','변경 내용과 사유가 필요합니다.',422)
                if data.assignee_user_id is not None:active_user(c,data.assignee_user_id);d['assignee_user_id']=data.assignee_user_id
                if data.due_at is not None:
                    d['due_at']=data.due_at
                    # A new deadline starts a new overdue observation episode;
                    # previous deadlines and observations remain in event history.
                    for f in ('first_displayed_at','first_checked_at','first_displayed_by','first_checked_by'):d[f]=None
            d.update(last_note=data.note,last_actor=user['user_id']);return d
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,work_id,data.model_dump(),change)

    @api.get('/corrective-actions/{work_id}/history')
    def history(work_id:str,response:Response,user=Depends(actor),after_version:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
        get(work_id,user)
        with available().engine.connect() as c:
            rows=c.execute(select(work_events).where(work_events.c.kind==KIND,work_events.c.work_id==work_id,
                work_events.c.version>after_version).order_by(work_events.c.version).limit(limit+1)).mappings().all()
        response.headers['Cache-Control']='no-store'
        return {'items':[{'operation':r['operation'],'version':r['version'],'actor_user_id':r['user_id'],
                         'received_at':r['received_at'],'snapshot':json.loads(r['response_json'])} for r in rows[:limit]],
                'next_after_version':rows[limit-1]['version'] if len(rows)>limit else None}

    @api.get('/admin/workflow/action-metrics')
    def metrics(response:Response,as_of:int|None=Query(None,ge=0),
                measurement_group:Literal['verification','internal-roleplay','field','unclassified']='unclassified',user=Depends(admin)):
        from .kpi_measurement import ActionTrial,MeasurementPacket,calculate
        store=available();cutoff=int(store.clock()) if as_of is None else as_of
        if cutoff>int(store.clock()):raise DomainError('INVALID_RANGE','미래 시점은 계산하지 않습니다.',422)
        latest=select(work_events.c.work_id,func.max(work_events.c.version).label('version')).where(
            work_events.c.kind==KIND,work_events.c.received_at<=cutoff).group_by(work_events.c.work_id).subquery()
        with store.engine.connect() as c:
            rows=c.execute(select(work_events.c.response_json).join(latest,(work_events.c.work_id==latest.c.work_id)&
                (work_events.c.version==latest.c.version)).where(work_events.c.kind==KIND).limit(2001)).all()
        if len(rows)>2000:raise DomainError('WORKFLOW_METRICS_TOO_LARGE','최대 2,000개 조치의 측정 범위입니다.',422)
        docs=[json.loads(r[0]) for r in rows];docs=[d for d in docs if d['measurement_group']==measurement_group]
        actions=[ActionTrial(action_id=d['work_id'],evidence_id=d['work_id'],**{f:d[f] for f in
            ('due_at','reported_at','confirmed_at','first_displayed_at','first_checked_at')}) for d in docs]
        packet=MeasurementPacket(protocol_version='server-action-workflow-v1',cohort=measurement_group,as_of=cutoff,actions=actions)
        response.headers['Cache-Control']='no-store'
        calculated=calculate(packet)
        return {'as_of':cutoff,'measurement_group':measurement_group,'action_count':len(docs),
            'calculation_version':calculated['calculation_version'],
            'results':[r for r in calculated['results'] if r['id'] in (12,13,14)],
            'historical_snapshot':True,'basis':'explicit_reported_events_not_independent_safety_verification',
            'evidence_contents_verified':False,'real_world_participation_verified':False,
            'get_is_not_display':True,'display_is_not_human_discovery':True}
