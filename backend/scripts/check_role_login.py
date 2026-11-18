"""Verify real role sessions over team HTTPS without reporting credentials/source text.

--verify-workflow creates a labelled assessment/TBM per role using the configured
E5 and model. These records remain for review. This does not test a login screen.
"""
import argparse
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

import httpx


def checked(response, status=200):
    # Bodies and headers can contain credentials; report only route/status.
    if response.status_code != status:
        raise AssertionError(f'{response.request.method} {response.request.url.path}: '
                             f'expected {status}, received {response.status_code}')
    return response.json()


def write_headers(headers):
    return {**headers, 'Idempotency-Key': 'role-check-' + secrets.token_hex(12)}


def verify_workflow(client, role, headers, output):
    from scripts.check_tbm_download import checked_pages
    import openpyxl

    output.mkdir(parents=True, exist_ok=True)
    name = f'[역할 API 검증] {role} ' + secrets.token_hex(5)
    search = checked(client.post('/api/v1/search/risk-candidates', headers=headers,
                                 json={'query': '물류센터 수동 대차 운반 작업'}))
    assert search['search_identity']['engine'] == 'e5' and search['items']
    candidate = search['items'][0]
    citation = candidate['citation_chunk_id']
    assert candidate['evidence']['chunk_id'] == citation
    draft = checked(client.post('/api/v1/drafts', headers=write_headers(headers), json={
        'work_text': '기능 검증용 입력: 물류 창고에서 수동 대차로 물품을 운반하며 작업자와 같은 통로를 이용합니다.',
        'chunk_ids': [citation]}))
    assert draft['status'] == 'draft' and draft['data']['candidates']
    stored_run = checked(client.get('/api/v1/drafts/' + draft['run_id'], headers=headers))
    assert stored_run['status'] == 'succeeded' and stored_run['model_name'].startswith('local:')
    assert draft['data']['candidates'][0]['citation_chunk_ids'] == [citation]
    site_headers = write_headers(headers)
    site = checked(client.post('/api/v1/sites', headers=site_headers, json={'name': name}), 201)
    assert checked(client.post('/api/v1/sites', headers=site_headers, json={'name': name}), 201) == site
    site_conflict = checked(client.post('/api/v1/sites', headers=site_headers,
                                        json={'name': name + ' changed'}), 409)
    assert site_conflict['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    preview = checked(client.post('/api/v1/drafts/' + draft['run_id'] + '/assessment-preview',
                                  headers=headers, json={
        'site_id': site['site_id'], 'title': name, 'task_name': '역할별 저장 시험',
        'selected_candidate_indexes': [0]}))
    assert preview['assessment_created'] is False
    assert preview['review']['items'][0]['citation_chunk_ids'] == [citation]
    payload = preview['payload']
    payload['document_state'] = 'saved'
    measure = '[시험 입력] 통행로 구분 · 실제 현장 조치 아님'
    risk_input = payload['tasks'][0]['risk_items'][0]
    risk_input.pop('current_measure_items', None)
    risk_input['current_measures'] = measure
    save_headers = write_headers(headers)
    document = checked(client.post('/api/v1/assessments', headers=save_headers, json=payload), 201)
    assert checked(client.post('/api/v1/assessments', headers=save_headers, json=payload), 201) == document
    route = '/api/v1/assessments/' + document['assessment_id']
    assert checked(client.get(route, headers=headers)) == document
    assert checked(client.get(route + '/revisions/' + str(document['version']), headers=headers)) == document
    risk = document['tasks'][0]['risk_items'][0]
    assert risk['origin_run_id'] == draft['run_id'] and risk['current_measures'] == measure

    for extension in ('xlsx', 'csv'):
        response = client.get(route + '/export.' + extension, headers=headers,
                              params={'expected_version': document['version']})
        if role == 'worker':
            checked(response, 403)
            continue
        assert response.status_code == 200 and response.content
        (output / ('assessment.' + extension)).write_bytes(response.content)
        expected = [name, risk['hazard'], measure]
        if extension == 'csv':
            assert all(value in response.content.decode('utf-8-sig') for value in expected)
        else:
            book = openpyxl.load_workbook(BytesIO(response.content), read_only=True)
            try:
                values = [str(cell) for sheet in book for row in sheet.values for cell in row if cell is not None]
                assert all(any(value in cell for cell in values) for value in expected)
            finally:
                book.close()

    tbm = checked(client.post('/api/v1/tbm/preparations', headers=write_headers(headers), json={
        'site_id': site['site_id'], 'title': name + ' TBM', 'work_text': '역할별 TBM 출력 연결 시험',
        'work_date': datetime.now(timezone(timedelta(hours=9))).date().isoformat(),
        'reference_chunk_ids': [citation],
        'assessment_reference': {'assessment_id': document['assessment_id'], 'version': document['version']}}), 201)
    tbm_route = '/api/v1/tbm/preparations/' + tbm['tbm_id']
    initial = checked(client.post(tbm_route + '/education', headers=write_headers(headers),
                                  json={'expected_version': tbm['version']}))
    change = checked(client.post(tbm_route + '/education/adapt-preview', headers=headers, json={
        'expected_version': initial['version'],
        'instruction': '평가표의 위험요인과 현재 조치를 먼저 보여주고 끝에는 작업자에게 물어볼 질문을 넣어 줘.'}))
    assert change['actions'] == ['risk_controls', 'crew_questions'] and change['saved'] is False
    assert checked(client.get(tbm_route, headers=headers)) == initial
    edit = {field: change[field] for field in ('expected_version', 'context_sha256', 'sections')}
    edit_headers = write_headers(headers)
    changed = checked(client.put(tbm_route + '/education', headers=edit_headers, json=edit))
    assert checked(client.put(tbm_route + '/education', headers=edit_headers, json=edit)) == changed
    assert changed['version'] == initial['version'] + 1
    assert changed['education']['sections'] == change['sections']
    first = changed['education']['sections'][0]
    assert risk['hazard'] in first['text'] and measure in first['text']
    assert first['reference_ids'] == [f"assessment:{document['assessment_id']}:v{document['version']}"]
    assert changed['education']['sections'][-1]['title'] == '작업자에게 묻기'
    conflict = checked(client.put(tbm_route + '/education', headers=write_headers(headers), json=edit), 409)
    assert conflict['error']['code'] == 'VERSION_CONFLICT'
    assert checked(client.get(tbm_route, headers=headers)) == changed
    assert checked(client.get(tbm_route + '/revisions/' + str(initial['version']), headers=headers)) == initial
    exports = []
    for revision in (initial, changed):
        response = client.get(tbm_route + '/education.pptx', headers=headers, params={'version': revision['version']})
        assert response.status_code == 200
        file = output / f"tbm-v{revision['version']}.pptx"
        file.write_bytes(response.content)
        exports.append({'version': revision['version'], 'pages': checked_pages(file, revision)})
    return {'role': role, 'e5_search': True, 'model_draft_and_citations': True,
            'site_retry_same_record': True, 'site_payload_conflict_rejected': True,
            'assessment_saved_and_retrieved': True, 'save_replay_same_record': True,
            'assessment_exports': 'denied_403' if role == 'worker' else 'content_verified',
            'model_adaptation_preview_read_only': True, 'adaptation_saved': True,
            'stale_version_rejected': True, 'old_revision_preserved': True,
            'pptx_content_and_provenance_verified': True, 'exports': exports,
            'assessment_id': document['assessment_id'], 'tbm_id': tbm['tbm_id']}


def load_accounts(paths):
    """Load explicitly supplied private files; never pick an arbitrary same-role user."""
    accounts = []
    for path in paths:
        try:
            rows = json.loads(Path(path).read_text(encoding='utf-8-sig'))['accounts']
        except (KeyError, TypeError, ValueError):
            raise ValueError('Invalid private verification account file') from None
        if not isinstance(rows, list) or not rows:
            raise ValueError('Nonempty private account list required')
        for row in rows:
            if (not isinstance(row, dict) or row.get('role') not in ('admin', 'worker', 'developer')
                    or any(not isinstance(row.get(k), str) or not row[k].strip()
                           for k in ('username', 'password', 'user_id'))):
                raise ValueError('Invalid private verification account entry')
            accounts.append(row)
    for key in ('role', 'user_id', 'username'):
        values = [row[key].lower() if key == 'username' else row[key] for row in accounts]
        if len(set(values)) != len(values):
            raise ValueError('Duplicate verification account role or identity')
    if not {'admin', 'worker'}.issubset({row['role'] for row in accounts}):
        raise ValueError('One admin and one worker verification account required')
    return accounts


def verify_permissions(client, role, headers):
    """Check the reported contract AND protected reads without creating business data."""
    workspace = checked(client.get('/api/v1/workspace', headers=headers))
    assert workspace['user']['role'] == role
    expected = {
        'manage_users': role == 'admin', 'admin_overview': role == 'admin',
        'send_reminders': role == 'admin', 'assessment_export': role in ('admin', 'developer'),
        'telemetry_export': role == 'developer', 'measurement_tools': role == 'developer',
    }
    for field, allowed in expected.items():
        if workspace['permissions'].get(field) is not allowed:
            raise AssertionError(f'{role} workspace permission mismatch: {field}')
    checks = []
    for route, allowed in (
        ('/admin/overview', role == 'admin'),
        ('/admin/users?limit=1', role == 'admin'),
        ('/admin/telemetry/events?from_ts=1&to_ts=2&limit=1', role == 'developer'),
        ('/admin/telemetry/summary?from_ts=1&to_ts=2', role == 'developer'),
        ('/admin/kpi/funnel?from_ts=1&to_ts=2&flow_version=assessment-v3-verification&ui_version=role-check',
         role == 'developer'),
    ):
        status = 200 if allowed else 403
        checked(client.get('/api/v1'+route, headers=headers), status)
        if not allowed:
            checked(client.get('/api/v1'+route, headers={**headers, 'X-User-Role':
                'admin' if route.startswith(('/admin/overview', '/admin/users')) else 'developer'}), 403)
        checks.append({'route': route, 'status': status})
    return {'role': role, 'permissions': expected, 'protected_reads': checks,
            'forged_role_header_rejected': True}


def verify_sessions(client, accounts, *, workflow_output=None):
    caps = checked(client.get('/api/v1/capabilities'))
    assert caps['user_access']['workflow_enforced'] is True
    required = caps['user_access']['password_login_required']
    checked(client.get('/api/v1/auth/me'), 401 if required else 200)
    workflows = []; permissions = []
    for account in accounts:
        role = account['role']
        response = client.post('/api/v1/auth/login', json={key: account[key] for key in ('username', 'password', 'role')})
        login = checked(response)
        headers = {'Authorization': 'Bearer ' + login['access_token']}
        try:
            assert login['user']['role'] == role and response.headers['cache-control'] == 'no-store'
            assert checked(client.get('/api/v1/auth/me', headers=headers))['user_id'] == account['user_id']
            checked(client.get('/api/v1/sites', headers=headers))
            permissions.append(verify_permissions(client, role, headers))
            for other_role in ('admin', 'worker', 'developer'):
                if other_role != role:
                    checked(client.post('/api/v1/auth/login', json={
                        'username': account['username'], 'password': account['password'], 'role': other_role}), 401)
            if workflow_output is not None:
                workflows.append(verify_workflow(client, role, headers, workflow_output / role))
        finally:
            checked(client.post('/api/v1/auth/logout', headers=headers))
        checked(client.get('/api/v1/auth/me', headers=headers), 401)
        checked(client.get('/api/v1/sites', headers=headers), 401)
    checked(client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer invalid'}), 401)
    roles = [account['role'] for account in accounts]
    missing = sorted(set(caps['user_access']['roles']) - set(roles))
    return {'completed': True, 'scope': 'actual_team_https_api_not_frontend_login_ui',
            'backend_commit': caps.get('backend_commit'), 'roles_verified': roles,
            'roles_not_verified': missing, 'all_advertised_roles_verified': not missing,
            'password_login_required': required, 'role_permissions': permissions,
            'wrong_role_logins_rejected': True, 'revoked_tokens_rejected': True,
            'tailnet_fallback_on_invalid_token': False, 'passwords_logged': False,
            'notifications_sent': False, 'workflows': workflows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', required=True, type=Path)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--accounts', action='append', type=Path, default=[],
                        help='Additional private account file, for example the separate developer file')
    parser.add_argument('--verify-workflow', action='store_true',
                        help='Create a labelled assessment/TBM per role with actual search/model services')
    args = parser.parse_args()
    parsed = urlsplit(args.origin)
    if (parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path
            or parsed.username or parsed.query or parsed.fragment or parsed.port):
        raise ValueError('Use team HTTPS origin')
    accounts = load_accounts([args.runtime_dir / 'login-accounts.json', *args.accounts])
    workflow_output = args.output.parent / (args.output.stem + '-workflows') if args.verify_workflow else None
    if args.output.exists() or args.output.is_symlink() or (workflow_output and workflow_output.exists()):
        raise ValueError('Use a new verification output path')
    with httpx.Client(base_url=args.origin, headers={'Origin': args.origin}, trust_env=False, timeout=180) as client:
        report = verify_sessions(client, accounts, workflow_output=workflow_output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report))


if __name__ == '__main__':
    main()
