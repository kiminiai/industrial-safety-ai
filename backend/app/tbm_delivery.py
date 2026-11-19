from .service_permissions import service_admin
"""Explicitly reported TBM delivery, separate from education preparation."""
import json
from typing import Annotated
from fastapi import Depends,Header,Query,Response
from pydantic import Field,model_validator
from sqlalchemy import select
from .models import StrictModel
from .errors import DomainError
from .access_store import work_items,work_events
from .workflow_api import ID,Text,Epoch,command,authorized
from .tbm_repository import TBMRepository
from .tbm_schema import installed

KIND='tbm_delivery'

class DeliveryContent(StrictModel):
    started_at:Epoch
    ended_at:Epoch
    participant_refs:Annotated[list[ID],Field(min_length=1,max_length=100)]
    education_content:Text
    action_notes:Text
    evidence_refs:Annotated[list[ID],Field(min_length=1,max_length=20)]

    @model_validator(mode='after')
    def valid(self):
        if self.ended_at<=self.started_at:raise ValueError('Delivery must end after it starts.')
        for values in (self.participant_refs,self.evidence_refs):
            if len(values)!=len(set(values)):raise ValueError('Duplicate participant or evidence reference.')
        return self

class NewDelivery(DeliveryContent):
    approved_request_id:ID
    tbm_id:ID
    tbm_version:Annotated[int,Field(strict=True,ge=1)]

class CorrectDelivery(DeliveryContent):
    expected_version:Annotated[int,Field(strict=True,ge=1)]
    correction_reason:Text

def install_routes(api,available,actor,admin,repo,enabled):
    def get(work_id,user):
        with available().engine.connect() as c:
            row=c.execute(select(work_items.c.payload_json).where(work_items.c.kind==KIND,work_items.c.work_id==work_id)).first()
        if not row:raise DomainError('NOT_FOUND','TBM 실시 보고가 없습니다.',404)
        doc=json.loads(row[0]);authorized(doc,user);return doc

    def validate_time(data,stamp):
        if data.ended_at>stamp:raise DomainError('FUTURE_DELIVERY','미래의 실시 완료를 보고할 수 없습니다.',422)

    @api.post('/tbm-deliveries',status_code=201)
    def create(data:NewDelivery,response:Response,user=Depends(actor),key:str|None=Header(None,alias='Idempotency-Key')):
        if not enabled:raise DomainError('TBM_PREPARATION_DISABLED','메인 TBM 준비 기능이 비활성 상태입니다.',503)
        with repo.db.engine.connect() as c:
            if not installed(c):raise DomainError('TBM_PREPARATION_DISABLED','메인 TBM 저장소가 준비되지 않았습니다.',503)
        preparation=TBMRepository(repo.db).get(data.tbm_id,data.tbm_version)
        def change(c,old,stamp):
            validate_time(data,stamp)
            source=c.execute(select(work_items.c.payload_json).where(work_items.c.kind=='assessment_request',
                work_items.c.work_id==data.approved_request_id).with_for_update()).first()
            if not source:raise DomainError('NOT_FOUND','승인된 작성 요청이 없습니다.',404)
            source=json.loads(source[0]);authorized(source,user)
            if source['state']!='approved':raise DomainError('APPROVAL_REQUIRED','승인된 평가표와 연결해 주세요.',409)
            ref=preparation['input'].get('assessment_reference') or {}
            if (ref.get('assessment_id'),ref.get('version'))!=(source['assessment_id'],source['assessment_version']):
                raise DomainError('TBM_REFERENCE_MISMATCH','TBM과 승인 평가표의 정확한 버전이 일치해야 합니다.',422)
            if preparation['input']['site_id']!=source['site_id']:
                raise DomainError('TBM_REFERENCE_MISMATCH','TBM과 승인 평가표의 현장이 다릅니다.',422)
            # One delivery per preparation revision; corrections append history.
            existing=c.execute(select(work_items.c.work_id,work_items.c.payload_json).where(work_items.c.kind==KIND).limit(2001)).all()
            if any((d['tbm_id'],d['tbm_version'])==(data.tbm_id,data.tbm_version) for d in (json.loads(x[1]) for x in existing)):
                raise DomainError('DELIVERY_ALREADY_REPORTED','해당 준비자료 버전은 이미 보고됐습니다. 수정 이력을 사용하세요.',409)
            if len(existing)>=2000:raise DomainError('DELIVERY_LIMIT','실시 보고 저장 한도를 확인해 주세요.',422)
            return {**data.model_dump(),'assignee_user_id':user['user_id'],'state':'reported',
                'created_at':stamp,'created_by':user['user_id'],'last_actor':user['user_id'],
                'assessment_id':source['assessment_id'],'assessment_version':source['assessment_version'],
                'approved_request_version':source['version'],'measurement_group':source['measurement_group'],
                'assertion':'human_report_not_independently_verified_attendance_or_legal_training',
                'participant_identity_verified':False,'evidence_contents_verified':False,'legal_training_credit_verified':False}
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,None,{**data.model_dump(),'operation':'report_delivery'},change)

    @api.get('/tbm-deliveries')
    def listing(response:Response,user=Depends(actor),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        q=select(work_items.c.payload_json).where(work_items.c.kind==KIND)
        if not service_admin(user):q=q.where(work_items.c.assignee_user_id==user['user_id'])
        with available().engine.connect() as c:
            rows=c.execute(q.order_by(work_items.c.updated_at.desc(),work_items.c.work_id).limit(limit+1).offset(offset)).all()
        response.headers['Cache-Control']='no-store'
        return {'items':[json.loads(x[0]) for x in rows[:limit]],'has_more':len(rows)>limit}

    @api.get('/tbm-deliveries/{work_id}')
    def detail(work_id:str,response:Response,user=Depends(actor)):
        response.headers['Cache-Control']='no-store';return get(work_id,user)

    @api.post('/tbm-deliveries/{work_id}/corrections')
    def correct(work_id:str,data:CorrectDelivery,response:Response,user=Depends(actor),key:str|None=Header(None,alias='Idempotency-Key')):
        def change(c,old,stamp):
            authorized(old,user);validate_time(data,stamp)
            if old['version']!=data.expected_version:raise DomainError('VERSION_CONFLICT','최신 실시 보고 버전을 확인하세요.',409)
            return {**old,**data.model_dump(exclude={'expected_version'}),'last_actor':user['user_id']}
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,work_id,{**data.model_dump(),'operation':'correct_delivery'},change)

    @api.get('/tbm-deliveries/{work_id}/history')
    def history(work_id:str,response:Response,user=Depends(actor),after_version:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
        get(work_id,user)
        with available().engine.connect() as c:
            rows=c.execute(select(work_events).where(work_events.c.kind==KIND,work_events.c.work_id==work_id,
                work_events.c.version>after_version).order_by(work_events.c.version).limit(limit+1)).mappings().all()
        response.headers['Cache-Control']='no-store'
        return {'items':[{'version':r['version'],'operation':r['operation'],'actor_user_id':r['user_id'],
            'received_at':r['received_at'],'snapshot':json.loads(r['response_json'])} for r in rows[:limit]],
            'next_after_version':rows[limit-1]['version'] if len(rows)>limit else None}
