"""Backend-only storage of client-reported cumulative page/step time."""
import hashlib
import json
from typing import Literal
from fastapi import Depends,Query,Response
from pydantic import Field,model_validator
from sqlalchemy import select,insert,update,func
from .models import StrictModel
from .access_store import visits,users
from .errors import DomainError


class Visit(StrictModel):
    visit_id:str=Field(min_length=8,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    page_id:str=Field(min_length=1,max_length=80,pattern=r'^[a-z0-9_-]+$')
    step_id:str=Field(default='page',min_length=1,max_length=80,pattern=r'^[a-z0-9_-]+$')
    revision:int=Field(strict=True,ge=1,le=1000000)
    elapsed_ms:int=Field(strict=True,ge=0,le=86400000)
    active_ms:int=Field(strict=True,ge=0,le=86400000)
    outcome:Literal['open','navigated','completed','abandoned','unknown']='open'

    @model_validator(mode='after')
    def valid_times(self):
        if self.active_ms>self.elapsed_ms:raise ValueError('active_ms must not exceed elapsed_ms')
        return self


def install_visit_routes(api,available,actor,admin):
    @api.put('/telemetry/visits')
    def collect(data:Visit,response:Response,user=Depends(actor)):
        store=available();payload=data.model_dump()
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        with store.transaction() as c:
            # Serialize per user so concurrent first delivery/retries cannot duplicate a visit.
            c.execute(select(users.c.user_id).where(users.c.user_id==user['user_id']).with_for_update()).one()
            key=(visits.c.user_id==user['user_id']) & (visits.c.visit_id==data.visit_id)
            old=c.execute(select(visits).where(key)).mappings().first()
            duplicate=False
            if old:
                if old['revision']==data.revision and old['payload_hash']==digest:duplicate=True
                elif (data.revision<=old['revision'] or old['outcome']!='open'
                      or old['page_id']!=data.page_id or old['step_id']!=data.step_id
                      or data.elapsed_ms<old['elapsed_ms'] or data.active_ms<old['active_ms']):
                    raise DomainError('VISIT_CONFLICT','방문 식별자·버전·누적 시간을 확인하세요.',409)
            stamp=int(store.clock())
            values={**payload,'payload_hash':digest,'updated_at':stamp}
            if not old:c.execute(insert(visits).values(**values,user_id=user['user_id'],received_at=stamp))
            elif not duplicate:c.execute(update(visits).where(key).values(**values))
        response.headers['Cache-Control']='no-store'
        return {'visit_id':data.visit_id,'revision':data.revision,'duplicate':duplicate,'measurement':'client_reported'}

    @api.get('/admin/telemetry/summary')
    def summary(response:Response,from_ts:int=Query(ge=0),to_ts:int=Query(ge=1),user=Depends(admin)):
        if not 0<to_ts-from_ts<=31*86400:
            raise DomainError('INVALID_RANGE','조회 기간은 최대 31일이며 종료 시각은 시작 이후여야 합니다.',422)
        with available().engine.connect() as c:
            rows=c.execute(select(visits.c.page_id,visits.c.step_id,visits.c.outcome,
                func.count().label('visits'),func.sum(visits.c.elapsed_ms).label('elapsed_ms'),
                func.sum(visits.c.active_ms).label('active_ms'))
                .where(visits.c.received_at>=from_ts,visits.c.received_at<to_ts)
                .group_by(visits.c.page_id,visits.c.step_id,visits.c.outcome)
                .order_by(visits.c.page_id,visits.c.step_id,visits.c.outcome)).mappings()
            items=[{**row,'visits':int(row['visits']),'elapsed_ms':int(row['elapsed_ms']),
                    'active_ms':int(row['active_ms'])} for row in rows]
        response.headers['Cache-Control']='no-store'
        return {'items':items,'from_ts':from_ts,'to_ts':to_ts,'time_basis':'first_server_receipt_utc',
                'measurement':'client_reported','automatic_dropout_inference':False,
                'open_visits_are_incomplete':True}
