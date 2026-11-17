"""Read-only reconciliation of stored workflow links, never a safety verdict."""
import csv
import io
import json

from fastapi import Depends, Query, Response
from sqlalchemy import select

from .access_store import work_items, work_events
from .errors import DomainError
from .tbm_repository import TBMRepository

CONTRACT = 'assessment-workflow-trace-v1'
REQUIRED = ['requested', 'submitted', 'approved', 'tbm_prepared', 'delivery_reported',
            'action_reported', 'action_confirmed']


def reconcile(store, repo, request_id, expected_version=None):
    # One account-DB transaction yields mutually consistent current/history rows.
    # Business revisions are immutable and resolved separately by exact version.
    with store.engine.begin() as c:
        row = c.execute(select(work_items.c.payload_json).where(work_items.c.kind == 'assessment_request',
            work_items.c.work_id == request_id)).first()
        if not row:
            raise DomainError('NOT_FOUND', '작성 요청을 찾을 수 없습니다.', 404)
        request = json.loads(row[0])
        if expected_version is not None and request['version'] != expected_version:
            raise DomainError('VERSION_CONFLICT', '작성 요청의 최신 버전을 다시 확인해 주세요.', 409)
        events = c.execute(select(work_events).where(work_events.c.kind == 'assessment_request',
            work_events.c.work_id == request_id).order_by(work_events.c.version).limit(501)).mappings().all()
        rows = c.execute(select(work_items.c.kind, work_items.c.payload_json).where(work_items.c.kind.in_(
            ['corrective_action', 'tbm_delivery', 'assessment_report'])).limit(2001)).all()
        if len(events) > 500 or len(rows) > 2000:
            raise DomainError('WORKFLOW_TRACE_TOO_LARGE', '연결 대조 범위를 초과했습니다. 일부만 성공으로 처리하지 않습니다.', 422)
    approvals = {e['version']: json.loads(e['response_json']) for e in events if e['operation'] == 'approve'}
    records = []
    stages = set()
    revisions = {}

    def revision_matches(aid, version):
        key = (aid, version)
        if key not in revisions:
            try:
                doc = repo.revision(aid, version)
                revisions[key] = doc['site_id'] == request['site_id']
            except DomainError as exc:
                if exc.status != 404:
                    raise
                revisions[key] = False
        return revisions[key]

    def add(stage, kind, work_id, version, aid, aver, stamp, *, approval_version=None, extra_valid=True):
        has_revision = aid is not None and aver is not None
        exists = revision_matches(aid, aver) if has_revision else None
        approval = approvals.get(approval_version) if approval_version is not None else None
        approval_matches = ((approval['assessment_id'], approval['assessment_version']) == (aid, aver)
                            if approval is not None else False) if approval_version is not None else None
        valid = extra_valid and (exists is True if has_revision else stage == 'requested')
        if approval_version is not None:
            valid = valid and approval_matches
        records.append(dict(stage=stage, kind=kind, work_id=work_id, version=version,
            assessment_id=aid, assessment_version=aver, received_at=stamp,
            approved_request_version=approval_version, immutable_assessment_exists_and_same_site=exists,
            matches_linked_approval=approval_matches,
            matches_current_submission=((aid, aver) == (request['assessment_id'], request['assessment_version'])) if has_revision else None,
            link_valid=bool(valid)))
        if valid:
            stages.add(stage)

    for e in events:
        stage = {'create': 'requested', 'submit': 'submitted', 'request_changes': 'changes_requested',
                 'approve': 'approved'}.get(e['operation'])
        if stage:
            d = json.loads(e['response_json'])
            add(stage, 'assessment_request', request_id, e['version'], d['assessment_id'],
                d['assessment_version'], e['received_at'])
    for kind, raw in sorted(rows, key=lambda row: (row[0], json.loads(row[1])['work_id'])):
        d = json.loads(raw)
        if kind == 'assessment_report':
            for selected in d['selections']:
                if selected['request_id'] == request_id:
                    assessment = selected['assessment']
                    add('report_selected', kind, d['work_id'], d['version'], assessment['assessment_id'],
                        assessment['version'], d['updated_at'], approval_version=selected['approved_request_version'])
            continue
        if d['approved_request_id'] != request_id:
            continue
        args = (kind, d['work_id'], d['version'], d['assessment_id'], d['assessment_version'], d['updated_at'])
        if kind == 'tbm_delivery':
            try:
                prep = TBMRepository(repo.db).get(d['tbm_id'], d['tbm_version'])
                ref = prep['input'].get('assessment_reference') or {}
                match = ((ref.get('assessment_id'), ref.get('version')) == (d['assessment_id'], d['assessment_version'])
                         and prep['input']['site_id'] == request['site_id'])
            except DomainError as exc:
                if exc.status != 404:
                    raise
                match = False
            add('tbm_prepared', 'tbm_preparation', d['tbm_id'], d['tbm_version'], d['assessment_id'],
                d['assessment_version'], d['updated_at'], approval_version=d['approved_request_version'], extra_valid=match)
            add('delivery_reported', *args, approval_version=d['approved_request_version'], extra_valid=match)
        else:
            add('action_assigned', *args[:-1], d['created_at'], approval_version=d['approved_request_version'])
            if d['reported_at'] is not None:
                add('action_reported', *args[:-1], d['reported_at'], approval_version=d['approved_request_version'])
            if d['state'] == 'confirmed' and d['confirmed_at'] is not None:
                add('action_confirmed', *args[:-1], d['confirmed_at'], approval_version=d['approved_request_version'],
                    extra_valid=d['reported_at'] is not None and d['confirmed_at'] >= d['reported_at'])
    # Never combine delivery for one approval with actions for another approval.
    groups = []
    for version, approval in sorted(approvals.items()):
        linked_stages = {r['stage'] for r in records if r['link_valid'] and r['approved_request_version'] == version}
        if 'requested' in stages:
            linked_stages.add('requested')
        if any(r['stage'] == 'approved' and r['version'] == version and r['link_valid'] for r in records):
            linked_stages.add('approved')
        previous_submits = [r for r in records if r['stage'] == 'submitted' and r['version'] < version]
        if previous_submits:
            submitted = previous_submits[-1]
            if submitted['link_valid'] and (submitted['assessment_id'], submitted['assessment_version']) == (
                    approval['assessment_id'], approval['assessment_version']):
                linked_stages.add('submitted')
        group_missing = [s for s in REQUIRED if s not in linked_stages]
        groups.append(dict(approved_request_version=version, assessment_id=approval['assessment_id'],
            assessment_version=approval['assessment_version'], missing_stages=group_missing,
            structurally_complete=not group_missing))
    complete_versions = [g['approved_request_version'] for g in groups if g['structurally_complete']]
    missing = groups[-1]['missing_stages'] if groups else [s for s in REQUIRED if s not in stages]
    invalid = sum(not r['link_valid'] for r in records)
    return dict(contract=CONTRACT, request_id=request_id, request_version=request['version'],
        current_state=request['state'], measurement_group=request.get('measurement_group', 'unclassified'),
        required_stages=REQUIRED, missing_stages=missing, invalid_link_count=invalid,
        structural_trace_complete=bool(complete_versions) and not invalid, records=records,
        approval_traces=groups, complete_approval_versions=complete_versions,
        current_approved_trace_complete=(request['state'] == 'approved' and request['version'] in complete_versions and not invalid),
        scope='recorded_document_links_and_reported_execution', current_approval_active=request['state'] == 'approved',
        historical_approval_is_current_approval=False, real_world_execution_verified=False,
        participant_identity_verified=False, automatic_kpi_packet_written=False,
        cross_system_timestamps_prove_order=False,
        tbm_prepared_timestamp_basis='delivery_link_recorded_at_not_preparation_creation',
        notice='명시적으로 연결된 업무와 불변 버전의 대조입니다. 생성자료만 있는 TBM은 실시보고가 아닙니다. 같은 초의 서버 시각만으로 시스템 간 선후관계나 실제 현장 수행을 입증하지 않습니다.')


def csv_content(report):
    fields = ['stage', 'kind', 'work_id', 'version', 'assessment_id', 'assessment_version',
              'received_at', 'approved_request_version', 'immutable_assessment_exists_and_same_site',
              'matches_linked_approval', 'matches_current_submission', 'link_valid']
    output = io.StringIO(newline=''); writer = csv.writer(output)
    header = ['contract', 'request_id', 'request_version', 'measurement_group', 'structural_trace_complete',
              'missing_stages', 'invalid_link_count']
    writer.writerow(header+fields)
    prefix = [report[k] if k != 'missing_stages' else '|'.join(report[k]) for k in header]
    for row in report['records']:
        writer.writerow(prefix+[row[k] for k in fields])
    return '\ufeff'+output.getvalue()


def install_routes(api, available, admin, repo):
    @api.get('/admin/assessment-requests/{request_id}/trace')
    def trace(request_id: str, response: Response, expected_version: int|None=Query(None, ge=1), user=Depends(admin)):
        response.headers['Cache-Control'] = 'no-store'
        return reconcile(available(), repo, request_id, expected_version)

    @api.get('/admin/assessment-requests/{request_id}/trace.csv')
    def export(request_id: str, expected_version: int|None=Query(None, ge=1), user=Depends(admin)):
        report = reconcile(available(), repo, request_id, expected_version)
        return Response(csv_content(report), media_type='text/csv; charset=utf-8', headers={
            'Cache-Control': 'no-store', 'Content-Disposition': 'attachment; filename="assessment-workflow-trace.csv"'})
