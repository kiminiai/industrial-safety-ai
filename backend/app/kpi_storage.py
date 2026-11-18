"""Immutable private measurement packets and explicit revision links."""
import hashlib
import json

from fastapi import Depends, Query, Response
from pydantic import Field
from sqlalchemy import insert, select

from .access_store import attempt_links, events, event_context, kpi_packets, users
from .errors import DomainError
from .kpi_measurement import Code, MeasurementPacket, calculate
from .models import StrictModel
from .step_events import Code as EventCode


class AttemptLink(StrictModel):
    attempt_id: EventCode
    assessment_id: Code
    assessment_version: int = Field(strict=True, ge=1)


def install_routes(api, available, actor, admin, repo):
    def save_link(data, response, user, review=False):
        # Check the immutable revision, not just whether the latest document exists.
        revision=repo.revision(data.assessment_id, data.assessment_version)
        if review and revision.get('document_state')!='saved':
            raise DomainError('REVIEW_REQUIRES_SAVED_DOCUMENT','검토한 저장본 버전을 선택해 주세요.',409)
        store = available()
        with store.transaction() as c:
            c.execute(select(users.c.user_id).where(users.c.user_id == user['user_id']).with_for_update()).one()
            own_events = select(events.c.sequence).where(events.c.user_id == user['user_id'],
                events.c.attempt_id == data.attempt_id, events.c.flow_id == ('service' if review else 'assessment'))
            if review:
                own_events=own_events.join(event_context,
                    (event_context.c.user_id==events.c.user_id)&(event_context.c.event_id==events.c.event_id)).where(
                    events.c.step_id=='saved_review',event_context.c.page_id=='assessment_saved_review')
            if not c.execute(own_events.limit(1)).first():
                raise DomainError('ATTEMPT_NOT_FOUND', '전송 완료된 본인의 해당 화면 이벤트가 필요합니다.', 409)
            key = ((attempt_links.c.user_id == user['user_id']) &
                   (attempt_links.c.attempt_id == data.attempt_id))
            old = c.execute(select(attempt_links).where(key)).mappings().all()
            if any(r['assessment_id'] != data.assessment_id or review and r['assessment_version']!=data.assessment_version for r in old):
                raise DomainError('ATTEMPT_LINK_CONFLICT', '동일 시도를 다른 평가표로 변경할 수 없습니다.', 409)
            duplicate = any(r['assessment_version'] == data.assessment_version for r in old)
            if not duplicate:
                c.execute(insert(attempt_links).values(user_id=user['user_id'], **data.model_dump(),
                                                       created_at=int(store.clock())))
        response.headers['Cache-Control'] = 'no-store'
        return {**data.model_dump(), 'duplicate': duplicate,
                'evidence': 'client_declared_link_revision_existence_verified', 'approval_verified': False}

    @api.post('/telemetry/attempt-links')
    def link(data: AttemptLink, response: Response, user=Depends(actor)):
        return save_link(data,response,user)

    @api.post('/telemetry/review-links')
    def link_review(data: AttemptLink, response: Response, user=Depends(actor)):
        return {**save_link(data,response,user,review=True),
                'link_kind':'saved_revision_review','review_completed_verified':False,
                'activity_measured':False}

    @api.get('/admin/telemetry/attempt-links')
    def links(response: Response, limit: int = Query(default=100, ge=1, le=1000),
              offset: int = Query(default=0, ge=0), user=Depends(admin)):
        with available().engine.connect() as c:
            rows = c.execute(select(attempt_links).order_by(attempt_links.c.created_at,
                attempt_links.c.user_id, attempt_links.c.attempt_id, attempt_links.c.assessment_version)
                .limit(limit+1).offset(offset)).mappings().all()
        response.headers['Cache-Control'] = 'no-store'
        return {'items': [{**{k:r[k] for k in ('attempt_id', 'assessment_id', 'assessment_version', 'created_at')},
                           'actor_key': hashlib.sha256(r['user_id'].encode()).hexdigest()} for r in rows[:limit]],
                'next_offset': offset+limit if len(rows)>limit else None, 'approval_verified': False}

    @api.put('/admin/kpi/packets/{packet_id}')
    def save(packet_id: Code, packet: MeasurementPacket, response: Response, user=Depends(admin)):
        raw = json.dumps(packet.model_dump(), sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        digest = hashlib.sha256(raw.encode()).hexdigest()
        store = available()
        with store.transaction() as c:
            # Serialize immutable insert/retries across administrators as well.
            c.execute(select(users.c.user_id).order_by(users.c.user_id).with_for_update()).all()
            old = c.execute(select(kpi_packets).where(kpi_packets.c.packet_id == packet_id)).mappings().first()
            if old and old['payload_hash'] != digest:
                raise DomainError('KPI_PACKET_CONFLICT', '저장된 측정 기록은 덮어쓰지 않습니다. 새 ID를 사용하세요.', 409)
            if not old:
                c.execute(insert(kpi_packets).values(packet_id=packet_id,user_id=user['user_id'],
                    payload_hash=digest,payload_json=raw,created_at=int(store.clock())))
        response.headers['Cache-Control'] = 'no-store'
        return {'packet_id': packet_id, 'sha256': digest, 'duplicate': bool(old), 'report': calculate(packet)}

    @api.get('/admin/kpi/packets/{packet_id}')
    def read(packet_id: Code, response: Response, user=Depends(admin)):
        with available().engine.connect() as c:
            row = c.execute(select(kpi_packets).where(kpi_packets.c.packet_id == packet_id)).mappings().first()
        if not row:
            raise DomainError('NOT_FOUND', '측정 기록을 찾지 못했습니다.', 404)
        response.headers['Cache-Control'] = 'no-store'
        packet = MeasurementPacket.model_validate_json(row['payload_json'])
        return {'packet_id': packet_id, 'sha256': row['payload_hash'], 'packet': packet.model_dump(),
                'report': calculate(packet)}
