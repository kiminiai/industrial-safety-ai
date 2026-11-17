"""Immutable client events for analysis; not an automatic explanation of dropout."""
import csv
import hashlib
import io
import json
from typing import Annotated, Literal

from fastapi import Depends, Query, Request, Response
from pydantic import Field, model_validator
from sqlalchemy import case, func, insert, select

from .access_store import events, users, event_context
from .errors import DomainError
from .models import StrictModel

Code = Annotated[str, Field(min_length=1, max_length=64, pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]*$')]


class StepEvent(StrictModel):
    event_id: Code
    session_id: Code
    attempt_id: Code
    flow_id: Literal['assessment', 'tbm', 'service']
    flow_version: Code
    ui_version: Code
    step_id: Code
    step_visit_id: Code
    event_index: int = Field(strict=True, ge=1, le=1000000)
    event_type: Literal['step_enter', 'step_progress', 'step_exit', 'step_complete', 'flow_complete', 'error',
                        'page_enter', 'page_exit', 'button_click', 'active_time']
    page_id: Code | None = None
    target: Code | None = None
    occurred_at: int = Field(strict=True, ge=0)
    elapsed_ms: int = Field(strict=True, ge=0, le=86400000)
    active_ms: int = Field(strict=True, ge=0, le=86400000)
    wait_ms: int = Field(default=0, strict=True, ge=0, le=86400000)
    request_id: Code | None = None
    error_code: Code | None = None
    outcome: Literal['open', 'navigated', 'completed', 'abandoned', 'unknown'] = 'open'

    @model_validator(mode='after')
    def valid_state(self):
        if self.active_ms > self.elapsed_ms:
            raise ValueError('active_ms must not exceed elapsed_ms')
        if self.wait_ms > self.elapsed_ms:
            raise ValueError('wait_ms must not exceed elapsed_ms')
        if self.event_type in ('step_complete', 'flow_complete') and self.outcome != 'completed':
            raise ValueError('Completion events require completed outcome')
        if self.event_type in ('step_enter', 'step_progress', 'error', 'page_enter', 'button_click', 'active_time') and self.outcome != 'open':
            raise ValueError('Nonterminal events require open outcome')
        if self.event_type in ('step_exit','page_exit') and self.outcome not in ('navigated', 'abandoned', 'unknown'):
            raise ValueError('Exit must distinguish navigation from explicit abandonment')
        if self.event_type in ('page_enter','page_exit','button_click','active_time') and self.page_id is None:
            raise ValueError('Page events require page_id')
        if self.event_type=='button_click' and self.target is None:
            raise ValueError('Button clicks require target')
        if self.event_type!='button_click' and self.target is not None:
            raise ValueError('Only button clicks accept target')
        return self


class EventBatch(StrictModel):
    events: list[StepEvent] = Field(min_length=1,max_length=100)


def install_step_event_routes(api, available, actor, admin):
    def save_one(c,store,user,data,stamp):
        payload = data.model_dump()
        for field in ('page_id','target'):
            if payload[field] is None:payload.pop(field)
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        owned = events.c.user_id == user['user_id']
        old = c.execute(select(events).where(owned, events.c.event_id == data.event_id)).mappings().first()
        if old:
            if old['payload_hash'] != digest:
                raise DomainError('EVENT_CONFLICT', '같은 이벤트 ID의 내용이 다릅니다.', 409)
            sequence, duplicate = old['sequence'], True
        else:
            attempt = owned & (events.c.attempt_id == data.attempt_id)
            first = c.execute(select(events).where(attempt).limit(1)).mappings().first()
            context = ('session_id', 'flow_id', 'flow_version', 'ui_version')
            if first and any(first[k] != payload[k] for k in context):
                raise DomainError('EVENT_CONFLICT', '작업 시도 중 흐름·화면 버전을 바꿀 수 없습니다.', 409)
            if c.execute(select(events.c.sequence).where(attempt, events.c.event_index == data.event_index)).first():
                raise DomainError('EVENT_CONFLICT', '같은 작업 시도의 이벤트 순서가 중복됩니다.', 409)
            visit = c.execute(select(events.c.step_id).where(attempt,
                events.c.step_visit_id == data.step_visit_id).limit(1)).first()
            if visit and visit.step_id != data.step_id:
                raise DomainError('EVENT_CONFLICT', '다른 단계 방문에는 새 방문 ID를 사용하세요.', 409)
            if data.page_id is not None:
                previous=c.execute(select(event_context.c.page_id).join(events,
                    (events.c.user_id==event_context.c.user_id)&(events.c.event_id==event_context.c.event_id))
                    .where(attempt,events.c.step_visit_id==data.step_visit_id,event_context.c.page_id.is_not(None)).limit(1)).first()
                if previous and previous.page_id!=data.page_id:
                    raise DomainError('EVENT_CONFLICT','다른 페이지 방문에는 새 방문 ID를 사용하세요.',409)
            result = c.execute(insert(events).values(**{k:v for k,v in payload.items() if k not in ('page_id','target')}, user_id=user['user_id'],
                received_at=stamp, payload_hash=digest))
            sequence, duplicate = result.inserted_primary_key[0], False
            if data.page_id is not None or data.target is not None:
                c.execute(insert(event_context).values(user_id=user['user_id'],event_id=data.event_id,
                    page_id=data.page_id,target=data.target))
        return {'event_id':data.event_id,'sequence':sequence,'duplicate':duplicate}

    def save_batch(items,response,user):
        store=available();stamp=int(store.clock())
        for index,data in enumerate(items):
            if not stamp-31*86400<=data.occurred_at<=stamp+300:
                raise DomainError('INVALID_EVENT_TIME',f'events[{index}] 발생 시각을 확인하세요.',422)
        results=[]
        with store.transaction() as c:
            c.execute(select(users.c.user_id).where(users.c.user_id==user['user_id']).with_for_update()).one()
            for index,data in enumerate(items):
                try:results.append(save_one(c,store,user,data,stamp))
                except DomainError as exc:
                    raise DomainError(exc.code,f'events[{index}]: '+exc.message,exc.status) from exc
        response.headers['Cache-Control']='no-store'
        return results

    @api.post('/telemetry/events')
    def collect(data:StepEvent,response:Response,user=Depends(actor)):
        return {**save_batch([data],response,user)[0],'measurement':'client_reported'}

    @api.post('/telemetry/events/batch')
    def collect_batch(data:EventBatch,response:Response,user=Depends(actor)):
        results=save_batch(data.events,response,user)
        duplicates=sum(item['duplicate'] for item in results)
        return {'success':True,'saved_count':len(results)-duplicates,'duplicate_count':duplicates,
                'received_count':len(results),'items':results,'atomic':True,'measurement':'client_reported'}

    def read_events(from_ts, to_ts, after, limit, flow_id, flow_version, ui_version):
        if not 0 < to_ts - from_ts <= 31 * 86400:
            raise DomainError('INVALID_RANGE', '조회 기간은 최대 31일입니다.', 422)
        query = select(events,event_context.c.page_id,event_context.c.target).select_from(events.outerjoin(event_context,
            (events.c.user_id==event_context.c.user_id)&(events.c.event_id==event_context.c.event_id))).where(events.c.received_at >= from_ts,
            events.c.received_at < to_ts, events.c.sequence > after)
        for column, value in ((events.c.flow_id, flow_id), (events.c.flow_version, flow_version),
                              (events.c.ui_version, ui_version)):
            if value is not None:
                query = query.where(column == value)
        with available().engine.connect() as c:
            raw = c.execute(query.order_by(events.c.sequence).limit(limit + 1)).mappings().all()
        items = []
        for row in raw[:limit]:
            item = {k: row[k] for k in StepEvent.model_fields}
            item.update(sequence=row['sequence'], received_at=row['received_at'],
                actor_key=hashlib.sha256(row['user_id'].encode()).hexdigest())
            items.append(item)
        return {'items': items, 'next_after': items[-1]['sequence'] if len(raw) > limit else None,
                'from_ts': from_ts, 'to_ts': to_ts, 'time_basis': 'server_receipt_utc',
                'measurement': 'client_reported', 'automatic_dropout_inference': False,
                'durations_are_cumulative_per_step_visit': True}

    @api.get('/admin/telemetry/events')
    @api.get('/admin/telemetry/events.csv')
    def export(request: Request, response: Response, from_ts: int = Query(ge=0), to_ts: int = Query(ge=1),
               after: int = Query(default=0, ge=0), limit: int = Query(default=500, ge=1, le=1000),
               flow_id: Literal['assessment', 'tbm', 'service'] | None = None,
               flow_version: Code | None = None, ui_version: Code | None = None,
               user=Depends(admin)):
        result = read_events(from_ts, to_ts, after, limit, flow_id, flow_version, ui_version)
        response.headers['Cache-Control'] = 'no-store'
        if not request.url.path.endswith('.csv'):
            return result
        output = io.StringIO(newline='')
        fields = ['sequence', 'actor_key', *StepEvent.model_fields, 'received_at']
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(result['items'])
        headers = {'Cache-Control': 'no-store', 'Content-Disposition': 'attachment; filename="step-events.csv"',
                   'X-Measurement': 'client-reported-cumulative', 'X-Time-Basis': 'server-receipt-utc'}
        if result['next_after'] is not None:
            headers['X-Next-After'] = str(result['next_after'])
        return Response(content='\ufeff' + output.getvalue(), media_type='text/csv; charset=utf-8', headers=headers)

    @api.get('/admin/telemetry/events/summary')
    def event_summary(response: Response, from_ts: int = Query(ge=0), to_ts: int = Query(ge=1),
                      flow_id: Literal['assessment', 'tbm', 'service'] | None = None,
                      flow_version: Code | None = None, ui_version: Code | None = None,
                      user=Depends(admin)):
        if not 0 < to_ts - from_ts <= 31 * 86400:
            raise DomainError('INVALID_RANGE', '조회 기간은 최대 31일입니다.', 422)
        filters = [events.c.received_at >= from_ts, events.c.received_at < to_ts]
        for column, value in ((events.c.flow_id, flow_id), (events.c.flow_version, flow_version),
                              (events.c.ui_version, ui_version)):
            if value is not None:
                filters.append(column == value)
        identity = [events.c.user_id, events.c.attempt_id, events.c.step_visit_id]
        dimensions = [events.c.flow_id, events.c.flow_version, events.c.ui_version, events.c.step_id]
        joined = events.outerjoin(event_context,
            (events.c.user_id == event_context.c.user_id) & (events.c.event_id == event_context.c.event_id))
        # Network arrival order is not event order. Use the last reported index,
        # not a sum of heartbeats or a maximum of possibly corrected timings.
        visits = select(*identity, *dimensions,
            func.max(events.c.event_index).label('last_index'),
            func.max(event_context.c.page_id).label('page_id'),
            func.count().label('event_count'),
            func.sum(case((events.c.event_type == 'button_click', 1), else_=0)).label('click_count'),
            func.sum(case((events.c.event_type == 'error', 1), else_=0)).label('error_count'),
        ).select_from(joined).where(*filters).group_by(*identity, *dimensions).subquery()
        last = visits.join(events,
            (visits.c.user_id == events.c.user_id) & (visits.c.attempt_id == events.c.attempt_id) &
            (visits.c.step_visit_id == events.c.step_visit_id) & (visits.c.last_index == events.c.event_index))
        group = [visits.c.flow_id, visits.c.flow_version, visits.c.ui_version, visits.c.step_id, visits.c.page_id]
        summary = select(*group, func.count().label('visit_count'),
            func.sum(visits.c.event_count).label('event_count'),
            func.sum(visits.c.click_count).label('click_count'),
            func.sum(visits.c.error_count).label('error_count'),
            func.sum(events.c.elapsed_ms).label('reported_elapsed_ms'),
            func.sum(events.c.active_ms).label('reported_active_ms'),
            func.sum(events.c.wait_ms).label('reported_wait_ms'),
        ).select_from(last).group_by(*group).order_by(*group).limit(1001)
        buttons = select(*dimensions, event_context.c.page_id, event_context.c.target,
            func.count().label('click_count')).select_from(joined).where(*filters,
            events.c.event_type == 'button_click').group_by(*dimensions, event_context.c.page_id,
                event_context.c.target).order_by(*dimensions, event_context.c.page_id,
                    event_context.c.target).limit(1001)
        with available().engine.connect() as c:
            rows = c.execute(summary).mappings().all()
            clicks = c.execute(buttons).mappings().all()
        if len(rows) > 1000 or len(clicks) > 1000:
            raise DomainError('SUMMARY_TOO_LARGE', '조회 기간이나 버전을 좁혀 다시 조회하세요.', 422)
        response.headers['Cache-Control'] = 'no-store'
        return {'items': [dict(row) for row in rows], 'buttons': [dict(row) for row in clicks],
                'from_ts': from_ts, 'to_ts': to_ts, 'time_basis': 'server_receipt_utc',
                'measurement': 'client_reported', 'duration_basis': 'last_event_index_per_visit_in_window',
                'durations_may_include_time_before_window': True,
                'clicks_are_successes': False, 'automatic_dropout_inference': False,
                'legacy_visits_included': False}
