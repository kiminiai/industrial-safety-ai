"""Latest cumulative visit values only. Version cohorts are never pooled."""
import hashlib
from collections import defaultdict
from statistics import median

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


def summarize_funnel(rows):
    """Observed starts only; edits and truncated histories cannot inflate a new-flow denominator."""
    cohorts = defaultdict(list)
    for event in rows:
        cohorts[(event['flow_id'], event['flow_version'], event['ui_version'])].append(event)
    output = []
    for (flow, version, ui), events_in_cohort in cohorts.items():
        order = (['task_input','hazard_search','draft_review','assessment_review']
                 if flow == 'assessment' and version.startswith('assessment-v3-') else
                 ['tbm_basic_info','tbm_work_info','tbm_education_review']
                 if flow == 'tbm' and version.startswith('tbm-v4-') else None)
        if order is None:
            output.append(dict(flow_id=flow,flow_version=version,ui_version=ui,
                               supported=False,reason='Unknown step contract; raw attempts remain available.'))
            continue
        attempts = defaultdict(list)
        for event in events_in_cohort:
            attempts[(event['user_id'],event['attempt_id'])].append(event)
        starts = {key for key, items in attempts.items() if any(
            e['event_type']=='step_enter' and e['step_id']==order[0] for e in items)}
        completed = {key for key in starts if any(e['event_type']=='flow_complete' and
            e['event_index'] > min(r['event_index'] for r in attempts[key] if
                r['event_type']=='step_enter' and r['step_id']==order[0]) for e in attempts[key])}
        steps = []
        for position, step in enumerate(order):
            reached, advanced, activities = set(), set(), []
            for key in starts:
                items = attempts[key]
                enters = [e['event_index'] for e in items if e['step_id']==step and e['event_type']=='step_enter']
                if not enters:
                    continue
                reached.add(key)
                next_events = [e for e in items if (
                    e['event_type']=='step_enter' and e['step_id']==order[position+1]
                    if position+1 < len(order) else e['event_type']=='flow_complete')]
                if any(e['event_index'] > min(enters) for e in next_events):
                    advanced.add(key)
                visits = {}
                for event in items:
                    if event['step_id']!=step:
                        continue
                    visit=event['step_visit_id']
                    if visit not in visits or event['event_index'] > visits[visit]['event_index']:
                        visits[visit]=event
                activities.append(sum(e['active_ms'] for e in visits.values()))
            steps.append(dict(step_id=step,reached_attempts=len(reached),advanced_attempts=len(advanced),
                next_step=order[position+1] if position+1<len(order) else 'flow_complete',
                conversion_percent=100*len(advanced)/len(reached) if reached else None,
                not_observed_advancing=len(reached-advanced),
                median_reported_nonwaiting_active_ms=median(activities) if activities else None))
        output.append(dict(flow_id=flow,flow_version=version,ui_version=ui,supported=True,
            observed_started_attempts=len(starts),observed_completed_started_attempts=len(completed),
            completion_percent=100*len(completed)/len(starts) if starts else None,
            attempts_without_observed_start=len(set(attempts)-starts),steps=steps))
    return {'cohorts':output,'basis':'observed_first_step_enter_in_receipt_window',
            'complete_history_verified':False,'automatic_dropout_inference':False,
            'activity_basis':'visible_focused_nonwaiting_client_reported',
            'quality_passed':None,'note':'기존 편집·구간 밖 시작·측정 누락은 신규 작성 분모에 넣지 않습니다. 미진행 관측을 실제 이탈로 확정하지 않습니다.'}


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
        return {**aggregate(rows,links),'funnel_summary':summarize_funnel(rows),'from_ts':from_ts,'to_ts':to_ts,'time_basis':'server_receipt_utc'}
