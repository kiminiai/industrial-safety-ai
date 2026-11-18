"""Read-only, version-scoped analysis handoff. Never infer human quality or dropout."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.kpi_compare import Window
from app.kpi_funnel import aggregate, summarize_funnel
from scripts.check_role_login import checked


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    window: Window
    flow_id: str = Field(pattern=r'^(assessment|tbm)$')
    purpose: str = Field(pattern=r'^(verification|participant_test)$')
    actor_keys: list[str] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def valid_selection(self):
        if not self.window.flow_version.startswith(self.flow_id + '-'):
            raise ValueError('Flow and version contract differ')
        if len(set(self.actor_keys)) != len(self.actor_keys):
            raise ValueError('Duplicate actor selections')
        if any(len(k) != 64 or any(c not in '0123456789abcdef' for c in k) for k in self.actor_keys):
            raise ValueError('Use private actor hashes, never account names')
        synthetic = self.window.flow_version.endswith('-verification')
        if synthetic != (self.purpose == 'verification'):
            raise ValueError('Verification and participant cohorts must stay separate')
        return self


def check_saved_results(client, headers, attempts):
    """Check linked immutable revisions, not a completion event or latest document.

    A client-declared link does not prove that this attempt created the revision,
    nor that the save occurred in the selected event receipt window.
    """
    cache = {}
    for attempt in attempts:
        if attempt['flow_id'] != 'assessment':
            attempt['saved_result_check'] = {'applicable': False,
                'reason': 'TBM has a separate document and revision contract'}
            continue
        references = []
        for link in attempt['result_links']:
            document_id, version = link['assessment_id'], link['assessment_version']
            if not isinstance(document_id, str) or not document_id or type(version) is not int or version < 1:
                raise ValueError('Invalid assessment result reference')
            key = (document_id, version)
            if key not in cache:
                reference = {'assessment_id': document_id, 'assessment_version': version}
                response = client.get('/api/v1/assessments/' + quote(document_id, safe='')
                    + '/revisions/' + str(version), headers=headers)
                if response.status_code == 404:
                    cache[key] = {**reference, 'revision_exists_verified': False,
                        'document_state': None, 'saved_revision_verified': False}
                else:
                    revision = checked(response)
                    if (revision.get('assessment_id') != document_id or
                            type(revision.get('version')) is not int or revision['version'] != version or
                            revision.get('document_state') not in ('draft', 'saved')):
                        raise ValueError('Assessment revision response does not match its reference')
                    cache[key] = {**reference, 'revision_exists_verified': True,
                        'document_state': revision['document_state'],
                        'saved_revision_verified': revision['document_state'] == 'saved'}
            # Only reference metadata is exported; no assessment text or account data.
            if cache[key] not in references:
                references.append(cache[key].copy())
        if len({r['assessment_id'] for r in references}) > 1:
            raise ValueError('One assessment attempt links different documents')
        missing = any(not r['revision_exists_verified'] for r in references)
        saved = any(r['saved_revision_verified'] for r in references)
        state = ('no_result_link' if not references else 'linked_revision_missing' if missing else
                 'saved_revision_verified' if saved else 'linked_draft_only')
        attempt['saved_result_check'] = {'applicable': True, 'state': state, 'references': references,
            'reported_completion': attempt['status'] == 'completed',
            'completion_with_saved_revision': attempt['status'] == 'completed' and saved and not missing,
            'link_basis': 'client_declared', 'attempt_produced_revision_verified': False,
            'save_in_event_window_verified': False, 'approval_verified': False,
            'quality_passed': None}


def collect(client, account, selection):
    """GET measurement data only. Authentication sessions are the only writes."""
    token = None
    try:
        login = checked(client.post('/api/v1/auth/login', json={k: account[k] for k in ('username', 'password')}))
        token = login['access_token']
        if login['user']['role'] != 'developer':
            raise ValueError('Measurement export requires a developer account')
        headers = {'Authorization': 'Bearer ' + token}
        params = selection.window.model_dump()
        rows, after, sequences, identities = [], 0, set(), set()
        for _ in range(10000):
            result = checked(client.get('/api/v1/admin/telemetry/events', headers=headers,
                params={**params, 'flow_id': selection.flow_id, 'after': after, 'limit': 1000}))
            page = result['items']
            previous_sequence = after
            for event in page:
                sequence = event['sequence']
                if sequence <= previous_sequence or sequence in sequences:
                    raise ValueError('Nonmonotonic or repeated export page')
                previous_sequence = sequence
                sequences.add(sequence)
                identity = (event['actor_key'], event['event_id'])
                if identity in identities:
                    raise ValueError('Repeated event identity')
                identities.add(identity)
                if (event['flow_id'], event['flow_version'], event['ui_version']) != (
                    selection.flow_id, selection.window.flow_version, selection.window.ui_version):
                    raise ValueError('Export returned an unrelated version')
                if event['actor_key'] in selection.actor_keys:
                    rows.append(event)
            if len(sequences) > 50000:
                raise ValueError('Shorten the window to the server calculation limit')
            cursor = result['next_after']
            if cursor is None:
                break
            if not page or cursor != page[-1]['sequence'] or cursor <= after:
                raise ValueError('Invalid export continuation')
            after = cursor
        else:
            raise ValueError('Export page limit exceeded; shorten the receipt window')
        server = checked(client.get('/api/v1/admin/kpi/funnel', headers=headers, params=params))
        # Reuse exactly the server calculation on the selected actors; the server
        # window may contain other actors, so its aggregate must not be relabelled.
        internal = [{**e, 'user_id': e['actor_key']} for e in rows]
        local = aggregate(internal, [])
        by_attempt = {(e['actor_key'], e['attempt_id']): e for e in server['items']}
        for attempt in local['items']:
            original = next(e['actor_key'] for e in rows
                if hashlib.sha256(e['actor_key'].encode()).hexdigest() == attempt['actor_key'])
            actual = by_attempt.get((original, attempt['attempt_id']))
            if actual is None:
                raise ValueError('Attempt missing from server calculation')
            for field in ('flow_id', 'flow_version', 'ui_version', 'status', 'observed_active_ms',
                          'activity_excluding_wait_ms', 'wait_ms', 'visits', 'steps'):
                if actual[field] != attempt[field]:
                    raise ValueError('Events changed during export or calculation differs; retry a closed window')
            attempt['actor_key'] = original
            attempt['result_links'] = actual['result_links']
        check_saved_results(client, headers, local['items'])
        missing = sorted(set(selection.actor_keys) - {e['actor_key'] for e in rows})
        return {'selection': selection.model_dump(), 'events': rows, 'attempts': local['items'],
                'funnel_summary': summarize_funnel(internal), 'missing_actor_keys': missing,
                'event_count': len(rows), 'server_attempt_calculation_matches': True,
                'time_basis': 'server_receipt_utc', 'business_documents_exported': False,
                'quality_passed': None, 'actual_human_experiment_verified': False,
                'automatic_dropout_inference': False}
    finally:
        if token:
            checked(client.post('/api/v1/auth/logout', headers={'Authorization': 'Bearer ' + token}))


def write_packet(report, destination):
    """Exclusive directory prevents silent replacement of previous observations."""
    destination.mkdir(parents=True, exist_ok=False)
    (destination / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    fields = ['sequence', 'actor_key', 'event_id', 'session_id', 'attempt_id', 'flow_id', 'flow_version',
              'ui_version', 'step_id', 'step_visit_id', 'event_index', 'event_type', 'page_id', 'target',
              'occurred_at', 'received_at', 'elapsed_ms', 'active_ms', 'wait_ms', 'outcome', 'error_code', 'request_id']
    with (destination / 'events.csv').open('w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(report['events'])
    (destination / 'README.txt').write_text(
        '비공개 분석 전달 자료. actor_key는 가명 식별자이며 공개 자료가 아닙니다.\n'
        'verification은 자동 검증 데이터이며 사용자 시험 성과에서 제외합니다.\n'
        'participant_test 선택만으로 실제 참여·동의·품질이 검증되지는 않습니다.\n'
        'received_at UTC [from_ts,to_ts) 기준. 창 밖 지연 도착·시작 이전 이력은 포함되지 않습니다.\n'
        '활동/대기 시간은 방문별 마지막 event_index의 누적값만 합산합니다. 원시 행을 모두 합치지 마세요.\n'
        '미관측 전환은 실제 이탈/태만/실패가 아닙니다. 최종 저장 완료는 품질·승인·이행 완료가 아닙니다.\n'
        '평가표 result_links와 별도 TBM 저장 문서는 다른 계약입니다. TBM 문서 연결은 별도 불변 버전으로 대조합니다.\n'
        'saved_result_check는 연결된 불변 평가표의 draft/saved 상태를 조회한 결과입니다. 최신본 상태를 대신 쓰지 않습니다.\n'
        '완료 이벤트만 있거나 연결본이 draft/누락이면 저장 검증 완료로 표시하지 않습니다.\n'
        '연결은 클라이언트 선언입니다. 해당 시도가 그 버전을 생성했는지·조회 구간 안에 저장됐는지·공식 M05 완료율은 별도 대조가 필요합니다.\n'
        'missing_actor_keys는 기록 미관측이며 참가자 수/실패 분모를 자동 보정하지 않습니다.\n', encoding='utf-8')
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.iterdir() if p.is_file()}
    (destination / 'sha256.json').write_text(json.dumps(hashes, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--accounts', required=True, type=Path)
    parser.add_argument('--selection', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
            or origin.path not in ('', '/') or origin.query or origin.fragment):
        parser.error('Use an explicitly selected HTTPS origin without credentials/path')
    if args.output.exists():
        parser.error('Output already exists')
    selection = Selection.model_validate_json(args.selection.read_text(encoding='utf-8-sig'))
    accounts = json.loads(args.accounts.read_text(encoding='utf-8-sig'))['accounts']
    account = next(a for a in accounts if a['role'] == 'developer')
    with httpx.Client(base_url=args.origin.rstrip('/'), headers={'Origin': args.origin.rstrip('/')},
                      trust_env=False, follow_redirects=False, timeout=60) as client:
        report = collect(client, account, selection)
    write_packet(report, args.output)
    print(json.dumps({'events': report['event_count'], 'attempts': len(report['attempts']),
                      'missing_actors': len(report['missing_actor_keys']), 'purpose': selection.purpose}))


if __name__ == '__main__':
    main()
