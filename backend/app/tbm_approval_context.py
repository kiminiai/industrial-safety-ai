"""Read-only, explicitly selected approval evidence for a TBM revision.

An exact reference is not evidence of attendance, content quality, or approval
before preparation. No KPI percentage is inferred from this single revision.
"""
import json

from fastapi import Depends, Path, Query, Response
from sqlalchemy import select

from .access_store import work_events, work_items
from .errors import DomainError
from .tbm_repository import TBMRepository
from .tbm_schema import installed


def reconcile(store, repo, document, request_id, approval_version, expected_request_version=None):
    with store.engine.begin() as c:
        row = c.execute(select(work_items.c.payload_json).where(
            work_items.c.kind == 'assessment_request', work_items.c.work_id == request_id)).first()
        if row is None:
            raise DomainError('NOT_FOUND', '작성 요청을 찾을 수 없습니다.', 404)
        current = json.loads(row[0])
        if expected_request_version is not None and current['version'] != expected_request_version:
            raise DomainError('VERSION_CONFLICT', '작성 요청의 최신 버전을 확인해 주세요.', 409)
        row = c.execute(select(work_events.c.operation, work_events.c.response_json).where(
            work_events.c.kind == 'assessment_request', work_events.c.work_id == request_id,
            work_events.c.version == approval_version)).first()
        if row is None or row[0] != 'approve':
            raise DomainError('INVALID_APPROVAL_VERSION', '실제 승인 이력 버전을 선택해 주세요.', 422)
        approved = json.loads(row[1])

    ref = document['input'].get('assessment_reference') or {}
    same_reference = (ref.get('assessment_id'), ref.get('version')) == (
        approved['assessment_id'], approved['assessment_version'])
    same_site = document['input']['site_id'] == approved['site_id']
    try:
        assessment = repo.revision(approved['assessment_id'], approved['assessment_version'])
        immutable_valid = (assessment['site_id'] == approved['site_id']
                           and assessment['document_state'] == 'saved')
    except DomainError as exc:
        if exc.status != 404:
            raise
        immutable_valid = False
    verified = same_reference and same_site and immutable_valid
    current_approved = (current['state'] == 'approved' and current['version'] == approval_version)
    return {
        'contract_version': 'tbm-approval-context-v1',
        'tbm_id': document['tbm_id'], 'tbm_version': document['version'],
        'request_id': request_id, 'request_version': current['version'],
        'approval_version': approval_version, 'assessment_reference': ref or None,
        'approval_assessment_reference': {'assessment_id': approved['assessment_id'],
                                         'version': approved['assessment_version']},
        'same_assessment_revision': same_reference, 'same_site': same_site,
        'approved_immutable_revision_exists': immutable_valid,
        'approved_snapshot_reference_verified': verified,
        'selected_approval_is_current': current_approved,
        'current_approved_reference_verified': verified and current_approved,
        'education_prepared': document.get('education') is not None,
        'measurement_group': approved['measurement_group'],
        'approval_before_preparation_verified': False,
        'human_reuse_verified': False, 'training_performed_verified': False,
        'condition_coverage_scored': False, 'kpi11_approved_reuse_percent': None,
        'notice': '선택한 승인 이력과 TBM 참조 버전만 대조합니다. 준비 전 승인·실제 재사용·교육 실시·조건 반영을 판정하지 않습니다.'}


def install_routes(api, available, developer, repo, enabled):
    @api.get('/admin/kpi/tbm/{tbm_id}/revisions/{version}/approval-context')
    def read(tbm_id: str, response: Response, version: int = Path(ge=1),
             request_id: str = Query(min_length=1, max_length=120),
             approval_version: int = Query(ge=1),
             expected_request_version: int | None = Query(None, ge=1), user=Depends(developer)):
        if not enabled:
            raise DomainError('TBM_PREPARATION_DISABLED', 'TBM 준비 기능이 비활성 상태입니다.', 503)
        with repo.db.engine.connect() as c:
            if not installed(c):
                raise DomainError('TBM_PREPARATION_DISABLED', 'TBM 저장소가 준비되지 않았습니다.', 503)
        document = TBMRepository(repo.db).get(tbm_id, version)
        result = reconcile(available(), repo, document, request_id, approval_version, expected_request_version)
        response.headers['Cache-Control'] = 'no-store'
        return result
