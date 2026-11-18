"""Exercise one chronological backend workflow on team HTTPS with private test accounts.

Creates labelled verification records; leaves them available for inspection. Never
claims browser operation, real training, safety quality or human KPI performance.
Private output includes rendered documents and must not be committed to Git.
"""
import argparse
import copy
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import secrets
import time
from urllib.parse import urlsplit

import httpx

from scripts.check_role_login import checked, write_headers, load_accounts
from scripts.check_tbm_download import checked_pages


def verify(client, admin, worker, worker_id, output):
    events = []

    def call(method, route, role, payload=None, status=200, replay=False):
        headers = {'admin': admin, 'worker': worker}[role]
        if method != 'GET':
            headers = write_headers(headers)
        options = {'headers': headers}
        if payload is not None:
            options['json'] = payload
        result = checked(client.request(method, '/api/v1'+route, **options), status)
        events.append({'sequence': len(events)+1, 'method': method, 'route': route,
                       'role': role, 'status': status})
        if replay:
            assert checked(client.request(method, '/api/v1'+route, **options), status) == result
        return result

    name = '[종단 API 합성 검증] ' + secrets.token_hex(6)
    site = call('POST', '/sites', 'worker', {'name': name}, 201, replay=True)
    request = call('POST', '/assessment-requests', 'admin', {
        'site_id': site['site_id'], 'title': name, 'assignee_user_id': worker_id,
        'due_at': int(time.time())+3600, 'instructions': '합성 검증 기록이며 실제 현장 수행 아님',
        'measurement_group': 'verification'}, 201, replay=True)
    request_route = '/assessment-requests/'+request['work_id']
    search = call('POST', '/search/risk-candidates', 'worker', {'query': '물류센터 수동 대차 운반 작업'})
    assert search['search_identity']['engine'] == 'e5' and search['items']
    citation = search['items'][0]['citation_chunk_id']
    assert search['items'][0]['evidence']['chunk_id'] == citation
    draft = call('POST', '/drafts', 'worker', {
        'work_text': '기능 검증용 입력: 물류 창고에서 수동 대차로 물품을 운반하며 작업자와 같은 통로를 이용합니다.',
        'chunk_ids': [citation]})
    assert draft['status'] == 'draft' and draft['data']['candidates']
    run = call('GET', '/drafts/'+draft['run_id'], 'worker')
    assert run['status'] == 'succeeded' and run['model_name'].startswith('local:')
    preview = call('POST', '/drafts/'+draft['run_id']+'/assessment-preview', 'worker', {
        'site_id': site['site_id'], 'title': name, 'task_name': '합성 종단 검증',
        'selected_candidate_indexes': [0]})
    assert preview['assessment_created'] is False
    payload = preview['payload']; payload['document_state'] = 'saved'
    risk_input = payload['tasks'][0]['risk_items'][0]
    risk_input.pop('current_measure_items', None)
    risk_input['current_measures'] = '[합성 v1] 보완 전 조치'
    first = call('POST', '/assessments', 'worker', payload, 201, replay=True)
    assessment_route = '/assessments/'+first['assessment_id']

    def transition(doc, operation, role, status=200, **fields):
        return call('POST', request_route+'/transitions', role, {
            'expected_version': doc['version'], 'operation': operation, **fields}, status)

    submitted = transition(request, 'submit', 'worker', assessment_id=first['assessment_id'], assessment_version=1)
    transition(submitted, 'approve', 'worker', 403)
    assert call('GET', request_route, 'admin') == submitted
    changes = transition(submitted, 'request_changes', 'admin', note='합성 시험: 조치 설명 보완')
    amended_payload = copy.deepcopy(payload)
    amended_payload['expected_version'] = first['version']
    measure = '[합성 v2] 통행로 구분 확인 · 실제 현장 조치 아님'
    amended_payload['tasks'][0]['risk_items'][0]['current_measures'] = measure
    second = call('PUT', assessment_route, 'worker', amended_payload)
    assert second['version'] == 2
    assert call('GET', assessment_route+'/revisions/1', 'worker') == first
    call('PUT', assessment_route, 'worker', amended_payload, 409)
    assert call('GET', assessment_route, 'worker') == second
    resubmitted = transition(changes, 'submit', 'worker', assessment_id=second['assessment_id'], assessment_version=2)
    approved = transition(resubmitted, 'approve', 'admin', note='합성 시험 승인, 안전성 판정 아님')
    assert approved['state'] == 'approved'
    risk = second['tasks'][0]['risk_items'][0]
    assert risk['origin_run_id'] == draft['run_id'] and risk['current_measures'] == measure
    for extension in ('csv', 'xlsx'):
        route = '/api/v1'+assessment_route+'/export.'+extension
        checked(client.get(route, headers=worker, params={'expected_version': 2}), 403)
        response = client.get(route, headers=admin, params={'expected_version': 2})
        assert response.status_code == 200 and response.content
        (output/('assessment-v2.'+extension)).write_bytes(response.content)
        if extension == 'csv':
            assert measure in response.content.decode('utf-8-sig')
        else:
            import openpyxl
            book = openpyxl.load_workbook(io.BytesIO(response.content), read_only=True)
            try:
                assert any(measure == value for sheet in book for row in sheet.values for value in row)
            finally:
                book.close()

    prep = call('POST', '/tbm/preparations', 'worker', {
        'site_id': site['site_id'], 'title': name+' TBM', 'work_text': '합성 종단 TBM 변경 검증',
        'work_date': datetime.now(timezone(timedelta(hours=9))).date().isoformat(),
        'reference_chunk_ids': [citation],
        'assessment_reference': {'assessment_id': second['assessment_id'], 'version': 2}}, 201)
    tbm_route = '/tbm/preparations/'+prep['tbm_id']
    initial = call('POST', tbm_route+'/education', 'worker', {'expected_version': prep['version']})
    adaptation = call('POST', tbm_route+'/education/adapt-preview', 'worker', {
        'expected_version': initial['version'],
        'instruction': '평가표의 위험요인과 현재 조치를 먼저 보여주고 끝에는 작업자에게 물어볼 질문을 넣어 줘.'})
    assert adaptation['actions'] == ['risk_controls', 'crew_questions'] and adaptation['saved'] is False
    assert call('GET', tbm_route, 'worker') == initial
    edit = {k: adaptation[k] for k in ('expected_version', 'context_sha256', 'sections')}
    changed = call('PUT', tbm_route+'/education', 'worker', edit, replay=True)
    assert changed['version'] == initial['version']+1 and changed['education']['sections'] == edit['sections']
    section = changed['education']['sections'][0]
    assert risk['hazard'] in section['text'] and measure in section['text']
    assert section['reference_ids'] == [f"assessment:{second['assessment_id']}:v2"]
    assert changed['education']['sections'][-1]['title'] == '작업자에게 묻기'
    assert call('GET', tbm_route+'/revisions/'+str(initial['version']), 'worker') == initial
    exports = []
    for revision in (initial, changed):
        response = client.get('/api/v1'+tbm_route+'/education.pptx', headers=worker, params={'version': revision['version']})
        assert response.status_code == 200
        path = output/f"tbm-v{revision['version']}.pptx"; path.write_bytes(response.content)
        exports.append({'version': revision['version'], 'pages': checked_pages(path, revision)})

    stamp = int(time.time())
    delivery = call('POST', '/tbm-deliveries', 'worker', {'approved_request_id': approved['work_id'],
        'tbm_id': changed['tbm_id'], 'tbm_version': changed['version'], 'started_at': stamp-60, 'ended_at': stamp-1,
        'participant_refs': ['synthetic-api-verification-only'], 'education_content': '합성 실시보고, 실제 교육 아님',
        'action_notes': '합성 자료 연결 검증', 'evidence_refs': ['synthetic-not-real-attendance']}, 201, replay=True)
    action = call('POST', '/corrective-actions', 'admin', {'approved_request_id': approved['work_id'],
        'title': name+' 조치', 'instructions': '합성 시험이며 실제 작업 아님',
        'assignee_user_id': worker_id, 'due_at': stamp-3600}, 201)
    action_route = '/corrective-actions/'+action['work_id']
    for operation, role in [('display_overdue', 'admin'), ('check_overdue', 'admin'),
                            ('report', 'worker'), ('confirm', 'admin')]:
        if operation == 'confirm':
            call('POST', action_route+'/transitions', 'worker', {'expected_version': action['version'],
                'operation': 'confirm', 'note': 'forbidden synthetic verification'}, 403)
            assert call('GET', action_route, 'admin') == action
        body = {'expected_version': action['version'], 'operation': operation, 'note': '합성 API 검증'}
        if operation == 'report':
            body['evidence_refs'] = ['synthetic-not-real-action']
        action = call('POST', action_route+'/transitions', role, body, replay=True)
    assert action['state'] == 'confirmed'
    report = call('POST', '/assessment-reports', 'admin', {'title': name+' 취합',
        'approved_request_ids': [approved['work_id']], 'commentary': '합성 검증, 공식 서식 아님'}, 201)
    report_route = '/api/v1/assessment-reports/'+report['work_id']+'/export.csv'
    checked(client.get(report_route, headers=worker, params={'expected_version': 1}), 403)
    response = client.get(report_route, headers=admin, params={'expected_version': 1})
    assert response.status_code == 200 and measure in response.content.decode('utf-8-sig')
    (output/'approved-report.csv').write_bytes(response.content)
    trace_route = '/admin'+request_route+'/trace'
    trace = call('GET', trace_route+'?expected_version='+str(approved['version']), 'admin')
    assert trace['structural_trace_complete'] and trace['current_approval_active']
    assert trace['current_approved_trace_complete'] and not trace['missing_stages'] and trace['invalid_link_count'] == 0
    assert not trace['real_world_execution_verified'] and not trace['automatic_kpi_packet_written']
    linked = [r for r in trace['records'] if r['approved_request_version'] is not None]
    assert linked and all(r['assessment_version'] == 2 and r['matches_linked_approval'] for r in linked)
    for suffix in ('', '.csv'):
        call('GET', trace_route+suffix, 'worker', status=403)
    response = client.get('/api/v1'+trace_route+'.csv', headers=admin)
    assert response.status_code == 200
    rows = list(csv.DictReader(io.StringIO(response.text.lstrip('\ufeff'))))
    assert len(rows) == len(trace['records']) and all(r['link_valid'] == 'True' for r in rows)
    (output/'workflow-trace.csv').write_bytes(response.content)
    assert call('GET', request_route, 'admin') == approved
    assert call('GET', action_route, 'admin') == action
    assert call('GET', assessment_route+'/revisions/1', 'worker') == first
    (output/'workflow-trace.json').write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'completed': True, 'chronological_http_calls': events, 'e5_search': True, 'local_model_draft': True,
        'mysql_assessment_saved_and_revised': True, 'immutable_v1_preserved': True,
        'forbidden_writes_leave_state_unchanged': True, 'stale_assessment_update_rejected': True,
        'tbm_adaptation_pptx_verified': True, 'exports': exports, 'linked_trace_complete': True,
        'request_id': request['work_id'], 'assessment_id': second['assessment_id'], 'tbm_id': changed['tbm_id'],
        'delivery_id': delivery['work_id'], 'action_id': action['work_id'], 'report_id': report['work_id'],
        'measurement_group': 'verification', 'browser_ui_tested': False, 'real_world_execution_verified': False,
        'notifications_sent': False, 'automatic_kpi_packet_written': False}


def verify_approval_context(client, headers, request_id, tbm_id, tbm_version):
    """Exercise both layers of authorization against an actual saved approval."""
    request_route = '/api/v1/assessment-requests/'+request_id
    approved = checked(client.get(request_route, headers=headers['admin']))
    assert approved['state'] == 'approved'
    route = f'/api/v1/admin/kpi/tbm/{tbm_id}/revisions/{tbm_version}/approval-context'
    params = {'request_id': request_id, 'approval_version': approved['version'],
              'expected_request_version': approved['version']}
    response = client.get(route, headers=headers['developer'], params=params)
    context = checked(response)
    assert response.headers['cache-control'] == 'no-store'
    assert context['current_approved_reference_verified'] and context['approved_snapshot_reference_verified']
    assert context['tbm_id'] == tbm_id and context['tbm_version'] == tbm_version
    assert context['assessment_reference'] == {
        'assessment_id': approved['assessment_id'], 'version': approved['assessment_version']}
    assert context['kpi11_approved_reuse_percent'] is None and not context['human_reuse_verified']
    for role in ('admin', 'worker'):
        checked(client.get(route, headers=headers[role], params=params), 403)
    assert checked(client.get(request_route, headers=headers['admin'])) == approved
    return {'developer_status': 200, 'admin_status': 403, 'worker_status': 403,
            'approval_unchanged': True, 'context': context}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', type=Path, required=True)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--accounts', action='append', type=Path, default=[],
                        help='Additional private account file, for example the separate developer file')
    args = parser.parse_args()
    parsed = urlsplit(args.origin)
    if (parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path
            or parsed.username or parsed.query or parsed.fragment or parsed.port):
        raise ValueError('Use team HTTPS origin')
    accounts = load_accounts([args.runtime_dir/'login-accounts.json', *args.accounts])
    # Refuse overwriting an earlier verification artifact directory.
    args.output_dir.mkdir(parents=True, exist_ok=False)
    headers = {}; identities = {}
    with httpx.Client(base_url=args.origin, headers={'Origin': args.origin}, trust_env=False, timeout=240) as client:
        caps = checked(client.get('/api/v1/capabilities'))
        assert caps['storage'] == 'mysql' and caps['user_access']['workflow_enforced']
        try:
            for account in accounts:
                login = checked(client.post('/api/v1/auth/login', json={k: account[k] for k in ('username', 'password', 'role')}))
                role = account['role']; headers[role] = {'Authorization': 'Bearer '+login['access_token']}
                identities[role] = login['user']['user_id']
                assert login['user']['role'] == role
            result = verify(client, headers['admin'], headers['worker'], identities['worker'], args.output_dir)
            result['developer_approval_context_verified'] = 'developer' in headers
            if 'developer' in headers:
                result['approval_context'] = verify_approval_context(client, headers,
                    result['request_id'], result['tbm_id'], result['exports'][-1]['version'])
            result['backend_commit'] = caps['backend_commit']
        finally:
            for header in headers.values():
                checked(client.post('/api/v1/auth/logout', headers=header))
        for header in headers.values():
            checked(client.get('/api/v1/auth/me', headers=header), 401)
    (args.output_dir/'verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'chronological_http_calls'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
