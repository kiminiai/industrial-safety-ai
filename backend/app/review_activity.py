"""Explicit review observations linked to immutable human review decisions.

Client/manual observations are evidence reports, not server-observed attention.
No document, workflow state, or approval is changed by these routes.
"""
import csv
import io
import json
from typing import Annotated, Literal

from fastapi import Depends, Header, Query, Response
from pydantic import Field, model_validator
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from .access_store import work_items, work_events
from .errors import DomainError
from .models import StrictModel
from .workflow_api import ID, command

KIND = 'review_observation'
VERSION = 'review-observation-v1'
Millis = Annotated[int, Field(strict=True, ge=0, le=4102444800999)]


class Segment(StrictModel):
    state: Literal['active', 'waiting', 'inactive']
    started_at_ms: Millis
    ended_at_ms: Millis

    @model_validator(mode='after')
    def ordered(self):
        if self.ended_at_ms <= self.started_at_ms:
            raise ValueError('An observation segment must have positive duration.')
        return self


class Observation(StrictModel):
    request_id: ID
    decision_version: Annotated[int, Field(strict=True, ge=1)]
    method: Literal['manual_observation', 'client_activity']
    evidence_id: ID
    coverage_complete: bool = Field(strict=True)
    segments: Annotated[list[Segment], Field(min_length=1, max_length=500)]

    @model_validator(mode='after')
    def ordered(self):
        for previous, current in zip(self.segments, self.segments[1:]):
            if current.started_at_ms != previous.ended_at_ms:
                raise ValueError('Segments must be ordered and contiguous; record pauses as inactive.')
        if self.segments[-1].ended_at_ms-self.segments[0].started_at_ms > 86400000:
            raise ValueError('A single review observation cannot exceed 24 hours.')
        return self


class Correction(Observation):
    expected_version: Annotated[int, Field(strict=True, ge=1)]


def decision_context(c, data, user):
    # Lock the parent after the actor/current observation locks, consistently with
    # other workflow mutations. The decision itself is an immutable event.
    parent = c.execute(select(work_items.c.work_id).where(
        work_items.c.kind == 'assessment_request', work_items.c.work_id == data.request_id
    ).with_for_update()).first()
    if not parent:
        raise DomainError('NOT_FOUND', '작성 요청을 찾을 수 없습니다.', 404)
    row = c.execute(select(work_events).where(work_events.c.kind == 'assessment_request',
        work_events.c.work_id == data.request_id, work_events.c.version == data.decision_version)).mappings().first()
    if not row or row['operation'] not in ('approve', 'request_changes'):
        raise DomainError('INVALID_REVIEW_DECISION', '실제 승인 또는 보완 요청 버전을 지정해 주세요.', 422)
    decision = json.loads(row['response_json'])
    if row['user_id'] != user['user_id'] or decision['assignee_user_id'] == user['user_id']:
        raise DomainError('FORBIDDEN', '해당 검토를 수행한 관리자만 관찰 기록을 작성할 수 있습니다.', 403)
    submission = c.execute(select(work_events).where(work_events.c.kind == 'assessment_request',
        work_events.c.work_id == data.request_id, work_events.c.version < data.decision_version,
        work_events.c.operation == 'submit').order_by(work_events.c.version.desc()).limit(1)).mappings().first()
    if not submission:
        raise DomainError('INVALID_REVIEW_DECISION', '연결된 제출 이력이 없습니다.', 422)
    # Workflow timestamps have second resolution. Include that decision second;
    # never infer that the full submission-to-decision interval was active time.
    if (data.segments[0].started_at_ms < submission['received_at']*1000 or
            data.segments[-1].ended_at_ms > (row['received_at']+1)*1000):
        raise DomainError('REVIEW_TIME_OUT_OF_RANGE', '관찰 구간은 제출 이후부터 검토 결정 시각 사이여야 합니다.', 422)
    return decision, submission['version']


def latest_observations(c, cutoff):
    latest = select(work_events.c.work_id, func.max(work_events.c.version).label('version')).where(
        work_events.c.kind == KIND, work_events.c.received_at <= cutoff).group_by(work_events.c.work_id).subquery()
    rows = c.execute(select(work_events.c.response_json).join(latest,
        (work_events.c.work_id == latest.c.work_id) & (work_events.c.version == latest.c.version)
    ).where(work_events.c.kind == KIND).limit(20001)).all()
    if len(rows) > 20000:
        raise DomainError('REVIEW_METRICS_TOO_LARGE', '관찰 기록이 측정 범위를 초과했습니다.', 422)
    return [json.loads(row[0]) for row in rows]


def activity_for_requests(c, documents, cutoff):
    approved = {d['work_id']: d for d in documents if d['state'] == 'approved'}
    if not approved:
        return {}, 0
    events = c.execute(select(work_events.c.work_id, work_events.c.version).where(
        work_events.c.kind == 'assessment_request', work_events.c.work_id.in_(approved),
        work_events.c.operation.in_(['approve', 'request_changes']), work_events.c.received_at <= cutoff
    ).limit(20001)).all()
    if len(events) > 20000:
        raise DomainError('REVIEW_METRICS_TOO_LARGE', '검토 이력이 측정 범위를 초과했습니다.', 422)
    observed = {(o['request_id'], o['decision_version']): o for o in latest_observations(c, cutoff)}
    rounds = {key: [] for key in approved}
    for work_id, version in events:
        rounds[work_id].append(observed.get((work_id, version)))
    result = {}
    for key, values in rounds.items():
        result[key] = (sum(v['active_ms'] for v in values)/1000
                       if values and all(v and v['coverage_complete'] for v in values) else None)
    return result, sum(value is not None for value in result.values())


def install_routes(api, available, admin):
    def mutate(data, user, key, observation_id=None):
        def change(c, old, stamp):
            if old:
                if old['reviewer_user_id'] != user['user_id']:
                    raise DomainError('FORBIDDEN', '본인의 관찰 기록만 정정할 수 있습니다.', 403)
                if old['version'] != data.expected_version:
                    raise DomainError('VERSION_CONFLICT', '최신 관찰 기록을 다시 확인해 주세요.', 409)
                if (old['request_id'], old['decision_version']) != (data.request_id, data.decision_version):
                    raise DomainError('REVIEW_LINK_IMMUTABLE', '관찰 기록의 검토 대상을 변경할 수 없습니다.', 422)
            decision, submitted_version = decision_context(c, data, user)
            existing = c.execute(select(work_items.c.work_id, work_items.c.payload_json).where(
                work_items.c.kind == KIND, work_items.c.assignee_user_id == user['user_id']).limit(20001)).all()
            if len(existing) > 20000:
                raise DomainError('REVIEW_METRICS_TOO_LARGE', '관찰 기록이 처리 범위를 초과했습니다.', 422)
            for other_id, raw in existing:
                other = json.loads(raw)
                if other_id == observation_id:
                    continue
                if (other['request_id'], other['decision_version']) == (data.request_id, data.decision_version):
                    raise DomainError('REVIEW_ALREADY_RECORDED', '이미 기록된 검토입니다. 기존 기록을 정정해 주세요.', 409)
                if any(max(a.started_at_ms, b['started_at_ms']) < min(a.ended_at_ms, b['ended_at_ms'])
                       for a in data.segments if a.state == 'active'
                       for b in other['segments'] if b['state'] == 'active'):
                    raise DomainError('REVIEW_ACTIVITY_OVERLAP', '다른 검토의 활동시간과 중복됩니다.', 409)
            totals = {state+'_ms': sum(s.ended_at_ms-s.started_at_ms for s in data.segments if s.state == state)
                      for state in ('active', 'waiting', 'inactive')}
            return {**data.model_dump(exclude={'expected_version'}), **totals,
                'contract': VERSION, 'state': 'recorded', 'reviewer_user_id': user['user_id'],
                'assignee_user_id': user['user_id'], 'created_at': old['created_at'] if old else stamp,
                'unique_reference': f'{data.request_id}:{data.decision_version}',
                'assessment_id': decision['assessment_id'], 'assessment_version': decision['assessment_version'],
                'submission_version': submitted_version, 'decision': decision['state'],
                'measurement_group': decision.get('measurement_group', 'unclassified'),
                'independently_verified': False, 'workflow_state_changed': False}
        try:
            return command(available(), user, key, KIND, observation_id,
                           {**data.model_dump(), 'operation': 'correct' if observation_id else 'observe'}, change)
        except IntegrityError as exc:
            if 'uq_work_request_assessment' in str(exc.orig) or 'service_work_items.kind, service_work_items.request_assessment_id' in str(exc.orig):
                raise DomainError('REVIEW_ALREADY_RECORDED', '이미 기록된 검토입니다. 기존 기록을 정정해 주세요.', 409) from None
            raise

    @api.post('/admin/review-observations', status_code=201)
    def create(data: Observation, response: Response, user=Depends(admin), key: str|None=Header(None, alias='Idempotency-Key')):
        response.headers['Cache-Control'] = 'no-store'
        return mutate(data, user, key)

    @api.put('/admin/review-observations/{observation_id}')
    def correct(observation_id: str, data: Correction, response: Response,
                user=Depends(admin), key: str|None=Header(None, alias='Idempotency-Key')):
        response.headers['Cache-Control'] = 'no-store'
        return mutate(data, user, key, observation_id)

    def records(request_id, cutoff):
        store = available()
        cutoff = int(store.clock()) if cutoff is None else cutoff
        if cutoff > int(store.clock()):
            raise DomainError('INVALID_RANGE', '미래 시점은 조회할 수 없습니다.', 422)
        with store.engine.connect() as c:
            if not c.execute(select(work_items.c.work_id).where(work_items.c.kind == 'assessment_request',
                work_items.c.work_id == request_id)).first():
                raise DomainError('NOT_FOUND', '작성 요청을 찾을 수 없습니다.', 404)
            items = [o for o in latest_observations(c, cutoff) if o['request_id'] == request_id]
        return {'contract': VERSION, 'as_of': cutoff, 'items': sorted(items, key=lambda o: o['decision_version']),
                'basis': 'reported_observations_not_independently_verified', 'workflow_state_changed': False}

    @api.get('/admin/review-observations')
    def listing(response: Response, request_id: str, as_of: int|None=Query(None, ge=0), user=Depends(admin)):
        response.headers['Cache-Control'] = 'no-store'
        return records(request_id, as_of)

    @api.get('/admin/review-observations.csv')
    def export(request_id: str, as_of: int|None=Query(None, ge=0), user=Depends(admin)):
        report = records(request_id, as_of)
        fields = ['request_id', 'decision_version', 'submission_version', 'assessment_id', 'assessment_version',
                  'work_id', 'version', 'method', 'evidence_id', 'coverage_complete', 'active_ms', 'waiting_ms',
                  'inactive_ms', 'measurement_group', 'updated_at']
        output = io.StringIO(newline=''); writer = csv.writer(output); writer.writerow(fields)
        for item in report['items']:
            writer.writerow([item[key] for key in fields])
        return Response('\ufeff'+output.getvalue(), media_type='text/csv; charset=utf-8', headers={
            'Cache-Control': 'no-store', 'Content-Disposition': 'attachment; filename="review-observations.csv"'})
