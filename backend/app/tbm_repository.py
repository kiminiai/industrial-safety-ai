"""Atomic, versioned TBM preparation snapshots. No model/network/meeting claims."""
import hashlib
import json
from datetime import date
import re
from sqlalchemy import select, insert, update, func, and_
from pydantic import ValidationError
from . import tables as core
from . import tbm_schema as t
from .db import now, acquire_operation_lock
from .errors import DomainError
from .repository import Repository, new_id
from .tbm_models import (PreparationInput, PreparationUpdate, PreparationDocument,
                         ReferenceSnapshot, canonical, input_warnings, MAX_SNAPSHOT_BYTES)


def sha(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def error(code, message, status=422):
    return DomainError(code, message, status)


def decode_snapshot(row, *, tbm_id=None, version=None):
    """A stored hash is checked again on reads/replays, not just on writes."""
    try:
        encoded = row['snapshot_json']
        if len(encoded.encode('utf-8')) > MAX_SNAPSHOT_BYTES or sha(encoded) != row['snapshot_sha256']:
            raise ValueError('Snapshot checksum mismatch.')
        result = PreparationDocument.model_validate_json(encoded)
        if tbm_id is not None and result.tbm_id != tbm_id:
            raise ValueError('Document ID mismatch.')
        if version is not None and result.version != version:
            raise ValueError('Version mismatch.')
        for column, expected in (('site_id', result.input.site_id), ('title', result.input.title),
                                 ('work_date', result.input.work_date)):
            if column in row and row[column] != expected:
                raise ValueError('Current metadata mismatch.')
        for reference in result.references:
            if sha(canonical(reference.data)) != reference.sha256:
                raise ValueError('Reference checksum mismatch.')
        if result.education is not None:
            from .tbm_education import validate_content
            try:
                validate_content(result.education, result.input.model_dump(mode='json'),
                                 [r.model_dump(mode='json') for r in result.references])
            except DomainError as exc:
                raise ValueError('Education context differs from snapshot.') from exc
        return result.model_dump(mode='json')
    except (KeyError, ValueError, TypeError, UnicodeError, ValidationError):
        raise error('TBM_SNAPSHOT_INVALID', '저장된 TBM 초안의 내용·버전을 확인하세요.', 503) from None


def source_snapshots(connection, payload: PreparationInput):
    """Resolve IDs against server data, never accept client-written source text."""
    site = connection.execute(select(core.sites.c.site_id).where(core.sites.c.site_id == payload.site_id)).fetchone()
    if site is None:
        raise error('SITE_NOT_FOUND', '등록된 현장을 선택하세요.')
    snapshots = []
    ref = payload.assessment_reference
    if ref is not None:
        row = connection.execute(select(core.assessment_revisions.c.snapshot_json).where(
            core.assessment_revisions.c.assessment_id == ref.assessment_id,
            core.assessment_revisions.c.version == ref.version)).fetchone()
        if row is None:
            raise error('ASSESSMENT_REFERENCE_NOT_FOUND', '선택한 위험성평가표 버전이 없습니다.')
        try:
            value = json.loads(row['snapshot_json'])
            if not isinstance(value, dict) or value.get('assessment_id') != ref.assessment_id or value.get('version') != ref.version:
                raise ValueError('Reference identity mismatch.')
        except (ValueError, TypeError):
            raise error('ASSESSMENT_REFERENCE_INVALID', '참조 평가표의 원본을 확인하세요.', 503) from None
        if value.get('site_id') != payload.site_id:
            raise error('ASSESSMENT_SITE_MISMATCH', '다른 현장의 평가표를 현재 현장 자료로 연결하지 않습니다.')
        if value.get('document_state') != 'saved':
            raise error('ASSESSMENT_REFERENCE_DRAFT', '작성 중인 평가표가 아닌 저장본 버전을 선택하세요.')
        snapshots.append(ReferenceSnapshot(reference_id=f'assessment:{ref.assessment_id}:v{ref.version}',
            kind='assessment_revision', sha256=sha(canonical(value)), data=value))
    if payload.reference_chunk_ids:
        # Same transaction snapshot for the metadata, source record and text.
        query = Repository._chunk_query().add_columns(core.source_records.c.raw_json,
                                                      core.source_records.c.content_sha256)
        rows = {r['chunk_id']: dict(r) for r in connection.execute(
            query.where(core.document_chunks.c.chunk_id.in_(payload.reference_chunk_ids)))}
        if set(rows) != set(payload.reference_chunk_ids):
            raise error('SOURCE_NOT_FOUND', '선택한 참고자료 중 없는 ID가 있습니다.')
        from .public_corpus import ensure_source_purpose, _view, SCOPE
        ensure_source_purpose(list(rows.values()), 'tbm')
        for chunk_id in payload.reference_chunk_ids:
            row = rows[chunk_id]
            if sha(row['raw_json']) != row['content_sha256']:
                raise error('SOURCE_INTEGRITY_ERROR', '참고자료 원본의 해시가 다릅니다.', 503)
            if row['usage_scope'] == SCOPE:
                value = _view(row)
                kind = 'public_reference'
            else:
                # Enterprise references are historical examples, NOT current facts.
                value = {k: v for k, v in row.items() if k != 'raw_json'}
                value['kind'] = 'historical_reference_not_current_site_fact'
                kind = 'enterprise_reference'
            snapshots.append(ReferenceSnapshot(reference_id=chunk_id, kind=kind,
                sha256=sha(canonical(value)), data=value))
    if len(canonical([s.model_dump() for s in snapshots]).encode('utf-8')) > 800000:
        raise error('TBM_REFERENCES_TOO_LARGE', '선택한 참고자료가 너무 큽니다. 항목 수를 줄이세요.')
    return snapshots


class TBMRepository:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def _revision(connection, tbm_id, version):
        row = connection.execute(select(t.revisions).where(t.revisions.c.tbm_id == tbm_id,
            t.revisions.c.version == version)).fetchone()
        if row is None:
            raise error('TBM_NOT_FOUND', 'TBM 초안 또는 해당 버전을 찾지 못했습니다.', 404)
        return decode_snapshot(row, tbm_id=tbm_id, version=version)

    def save(self, payload: PreparationInput, request_key: str, tbm_id=None, *, resolved_media=None):
        if not isinstance(request_key, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}', request_key):
            raise error('IDEMPOTENCY_KEY_REQUIRED', '8~100자의 고유 Idempotency-Key가 필요합니다.')
        if (tbm_id is None) == isinstance(payload, PreparationUpdate):
            raise error('TBM_INPUT_INVALID', '생성과 수정 요청 형식을 확인하세요.')
        scope = 'create' if tbm_id is None else 'update:' + tbm_id
        if len(scope) > 160:
            raise error('TBM_INPUT_INVALID', '올바른 TBM ID가 필요합니다.')
        request_hash = sha(canonical(payload.model_dump(mode='json')))
        with self.db.session(write=True) as connection:
            acquire_operation_lock(connection, 'tbm:' + sha(scope + '|' + request_key))
            old_request = connection.execute(select(t.requests).where(t.requests.c.scope == scope,
                t.requests.c.request_key == request_key).with_for_update()).fetchone()
            if old_request is not None:
                if old_request['request_sha256'] != request_hash:
                    raise error('IDEMPOTENCY_CONFLICT', '같은 요청 키를 다른 내용으로 재사용했습니다.', 409)
                return self._revision(connection, old_request['tbm_id'], old_request['version'])
            old = None
            if tbm_id is not None:
                row = connection.execute(select(t.preparations).where(
                    t.preparations.c.tbm_id == tbm_id).with_for_update()).fetchone()
                if row is None:
                    raise error('TBM_NOT_FOUND', '수정할 TBM 초안이 없습니다.', 404)
                if row['version'] != payload.expected_version:
                    raise error('VERSION_CONFLICT', '다른 수정이 먼저 저장됐습니다. 최신 초안을 확인하세요.', 409)
                old = decode_snapshot(row, tbm_id=tbm_id, version=row['version'])
                if old['input']['site_id'] != payload.site_id:
                    raise error('TBM_SITE_IMMUTABLE', '현장 변경은 새 TBM 초안으로 작성하세요.')
            inputs = PreparationInput.model_validate(payload.model_dump(exclude={'expected_version', 'education'}))
            references = source_snapshots(connection, inputs)
            education = getattr(payload, 'education', None)
            if education is not None:
                selected_media = [m.model_dump(mode='json') for m in education.media]
                previous_media = ((old or {}).get('education') or {}).get('media', [])
                authorized_media = ([m.model_dump(mode='json') for m in resolved_media]
                                    if resolved_media is not None else previous_media)
                if selected_media != authorized_media:
                    raise error('TBM_MEDIA_SELECTION_REQUIRED', '참고자료 변경은 검토된 목록에서 선택해 저장하세요.', 422)
                from .tbm_education import validate_content
                validate_content(education, inputs.model_dump(mode='json'), [r.model_dump(mode='json') for r in references])
            stamp = now()
            document = PreparationDocument(tbm_id=tbm_id or new_id('tbm'),
                version=old['version'] + 1 if old else 1, input=inputs, references=references,
                created_at=old['created_at'] if old else stamp, updated_at=stamp,
                warnings=input_warnings(inputs), education=education,
                model_generated=bool(education and education.model_generated))
            result = document.model_dump(mode='json')
            encoded = canonical(result)
            if len(encoded.encode('utf-8')) > MAX_SNAPSHOT_BYTES:
                raise error('TBM_SNAPSHOT_TOO_LARGE', 'TBM 초안 용량 한도를 초과했습니다.')
            values = dict(site_id=inputs.site_id, title=inputs.title, work_date=inputs.work_date,
                version=document.version, updated_at=stamp, snapshot_json=encoded, snapshot_sha256=sha(encoded))
            if old:
                changed = connection.execute(update(t.preparations).where(t.preparations.c.tbm_id == tbm_id,
                    t.preparations.c.version == payload.expected_version).values(**values))
                if changed.rowcount != 1:
                    raise error('VERSION_CONFLICT', 'TBM 초안 버전이 변경됐습니다.', 409)
            else:
                connection.execute(insert(t.preparations).values(tbm_id=document.tbm_id,
                    created_at=stamp, **values))
            connection.execute(insert(t.revisions).values(tbm_id=document.tbm_id, version=document.version,
                snapshot_json=encoded, snapshot_sha256=sha(encoded), created_at=stamp))
            connection.execute(insert(t.requests).values(scope=scope, request_key=request_key,
                request_sha256=request_hash, tbm_id=document.tbm_id, version=document.version, created_at=stamp))
            return result

    def saved_request(self, tbm_id, request_key):
        """Read-only recovery of a committed response; save still verifies its payload hash."""
        with self.db.session() as connection:
            row = connection.execute(select(t.requests).where(
                t.requests.c.scope == 'update:' + tbm_id, t.requests.c.request_key == request_key)).fetchone()
            return self._revision(connection, tbm_id, row['version']) if row is not None else None

    def get(self, tbm_id, version=None):
        with self.db.session() as connection:
            if version is not None:
                return self._revision(connection, tbm_id, version)
            row = connection.execute(select(t.preparations).where(t.preparations.c.tbm_id == tbm_id)).fetchone()
            if row is None:
                raise error('TBM_NOT_FOUND', 'TBM 초안을 찾지 못했습니다.', 404)
            return decode_snapshot(row, tbm_id=tbm_id, version=row['version'])

    def history(self, tbm_id):
        with self.db.session() as connection:
            if connection.execute(select(t.preparations.c.tbm_id).where(t.preparations.c.tbm_id == tbm_id)).fetchone() is None:
                raise error('TBM_NOT_FOUND', 'TBM 초안을 찾지 못했습니다.', 404)
            return {'items': [dict(r) for r in connection.execute(select(t.revisions.c.version,
                t.revisions.c.created_at, t.revisions.c.snapshot_sha256)
                .where(t.revisions.c.tbm_id == tbm_id).order_by(t.revisions.c.version))]}

    def list(self, *, site_id=None, date_from=None, date_to=None, limit=20, offset=0):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 100000:
            raise error('TBM_QUERY_INVALID', '조회 범위를 확인하세요.')
        for value in (date_from, date_to):
            if value is not None:
                try:
                    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
                        raise ValueError('Invalid date.')
                    date.fromisoformat(value)
                except ValueError:
                    raise error('INVALID_DATE_FILTER', '날짜는 실제 존재하는 YYYY-MM-DD 값이어야 합니다.') from None
        if date_from and date_to and date_from > date_to:
            raise error('INVALID_DATE_RANGE', '시작일은 종료일보다 늦을 수 없습니다.')
        conditions = []
        if site_id is not None:
            conditions.append(t.preparations.c.site_id == site_id)
        if date_from:
            conditions.append(t.preparations.c.work_date >= date_from)
        if date_to:
            conditions.append(t.preparations.c.work_date <= date_to)
        query = select(t.preparations.c.tbm_id, t.preparations.c.site_id, t.preparations.c.title,
            t.preparations.c.work_date, t.preparations.c.version, t.preparations.c.created_at,
            t.preparations.c.updated_at).where(*conditions)
        with self.db.session() as connection:
            total = connection.execute(select(func.count()).select_from(query.subquery())).scalar()
            rows = connection.execute(query.order_by(t.preparations.c.updated_at.desc(), t.preparations.c.tbm_id)
                .limit(limit).offset(offset))
            return {'total': total, 'items': [{**dict(row), 'document_state': 'draft',
                'meeting_status': 'not_recorded'} for row in rows], 'date_basis': 'work_date'}

    def reference_status(self, tbm_id):
        document = self.get(tbm_id)
        ref = document['input']['assessment_reference']
        result = {'tbm_id': tbm_id, 'version': document['version'], 'content_changed': False,
                  'assessment_reference': None}
        if ref is not None:
            with self.db.session() as connection:
                current = connection.execute(select(core.assessments.c.version).where(
                    core.assessments.c.assessment_id == ref['assessment_id'])).fetchone()
            result['assessment_reference'] = {**ref,
                'latest_version': current['version'] if current else None,
                'newer_version_available': current is not None and current['version'] > ref['version'],
                'notice': '새 버전은 자동 적용하지 않습니다. 확인 후 명시적으로 버전을 선택해 수정하세요.'}
        return result
