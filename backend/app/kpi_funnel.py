"""Latest cumulative visit values only. Version cohorts are never pooled."""
import hashlib
from collections import defaultdict

from fastapi import Depends, Query, Response
from sqlalchemy import select

from .access_store import events, attempt_links
from .errors import DomainError
from .step_events import Code


def aggregate(rows, links):
    attempts = defaultdict(list)
    for row in rows:
        attempts[(row['user_id'], row['attempt_id'])].append(row)
    linked = defaultdict(list)
    for row in links:
        linked[(row['user_id'], row['attempt_id'])].append({
            'assessment_id': row['assessment_id'], 'assessment_version': row['assessment_version']})
    output = []
    for key, items in attempts.items():
        visits = {}
        for event in items:
            visit = event['step_visit_id']
            if visit not in visits or event['event_index'] > visits[visit]['event_index']:
                visits[visit] = event
        terminal = [e for e in items if e['event_type'] == 'flow_complete']
        # Legacy active_ms overlaps network waits. It cannot be converted by naive subtraction
        # because wait_ms may include periods when the tab was hidden.
        exclusive = ('-v3-' in items[0]['flow_version'] or
                     items[0]['flow_id'] == 'tbm' and items[0]['flow_version'].startswith('tbm-v4-'))
        output.append({'actor_key': hashlib.sha256(key[0].encode()).hexdigest(), 'attempt_id': key[1],
            'flow_id':items[0]['flow_id'],'flow_version':items[0]['flow_version'],'ui_version':items[0]['ui_version'],
            'status':'completed' if terminal else ('abandoned' if any(e['outcome']=='abandoned' for e in items) else 'open_or_unknown'),
            'observed_active_ms':sum(e['active_ms'] for e in visits.values()),
            'activity_excluding_wait_ms':sum(e['active_ms'] for e in visits.values()) if exclusive else None,
            'wait_ms':sum(e['wait_ms'] for e in visits.values()),
            'activity_basis':'visible_focused_nonwaiting' if exclusive else 'legacy_active_wait_overlap_unknown',
            'visits':len(visits),'steps':sorted({e['step_id'] for e in items}),
            'result_links':linked[key], 'complete_history_verified':False})
    return {'items': output, 'measurement':'client_reported', 'automatic_dropout_inference':False,
            'quality_passed':None,'note':'조회 구간에 수신된 이벤트만 집계합니다. 전체 이력·품질 통과·실제 관찰 시간과 대조해야 합니다.'}


def install_routes(api, available, admin):
    @api.get('/admin/kpi/funnel')
    def funnel(response: Response, from_ts:int=Query(ge=0),to_ts:int=Query(ge=1),
               flow_version:Code=Query(),ui_version:Code=Query(),user=Depends(admin)):
        if not 0 < to_ts-from_ts <= 31*86400:
            raise DomainError('INVALID_RANGE','조회 기간은 최대 31일입니다.',422)
        with available().engine.connect() as c:
            rows=c.execute(select(events).where(events.c.received_at>=from_ts,events.c.received_at<to_ts,
                events.c.flow_version==flow_version,events.c.ui_version==ui_version)
                .order_by(events.c.sequence).limit(50001)).mappings().all()
            if len(rows)>50000:
                raise DomainError('KPI_RANGE_TOO_LARGE','누락 집계를 방지하기 위해 조회 기간을 줄여 주세요.',422)
            # Bounded join retrieves only mappings for the selected attempt events.
            query=select(attempt_links).join(events,(attempt_links.c.user_id==events.c.user_id)&
                (attempt_links.c.attempt_id==events.c.attempt_id)).where(events.c.received_at>=from_ts,
                events.c.received_at<to_ts,events.c.flow_version==flow_version,events.c.ui_version==ui_version).distinct()
            links=c.execute(query).mappings().all()
        response.headers['Cache-Control']='no-store'
        return {**aggregate(rows,links),'from_ts':from_ts,'to_ts':to_ts,'time_basis':'server_receipt_utc'}
