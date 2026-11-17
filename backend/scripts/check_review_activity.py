"""Verify synthetic review observations on existing private team HTTPS.

Creates one labelled E5/LLM assessment and changed TBM/PPTX through the worker,
then two human-workflow test decisions and synthetic observation intervals.
Intervals are deliberate test data, never actual reviewer efficiency results.
No notifications are sent. Existing private verification accounts are used.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
from pathlib import Path
import secrets
import time
from urllib.parse import urlsplit

import httpx

from scripts.check_role_login import checked, verify_workflow, write_headers


def verify(client, accounts, output):
    headers, identities = {}, {}
    for account in accounts:
        result = checked(client.post('/api/v1/auth/login', json={
            'username': account['username'], 'password': account['password']}))
        headers[account['role']] = {'Authorization': 'Bearer '+result['access_token']}
        identities[account['role']] = result['user']['user_id']
    try:
        worker, admin = headers['worker'], headers['admin']
        workflow = verify_workflow(client, 'worker', worker, output/'workflow')
        source_url = '/api/v1/assessments/'+workflow['assessment_id']
        source = checked(client.get(source_url, headers=worker))
        request = checked(client.post('/api/v1/assessment-requests', headers=write_headers(admin), json={
            'site_id': source['site_id'], 'title': '[합성 검증] 관리자 검토 관찰',
            'assignee_user_id': identities['worker'], 'due_at': int(time.time())+86400,
            'instructions': 'API 연결 검증 자료입니다. 실제 현장 검토·교육 실적이 아닙니다.',
            'measurement_group': 'verification'}), 201)
        route = '/api/v1/assessment-requests/'+request['work_id']

        def transition(doc, operation, who, **extra):
            return checked(client.post(route+'/transitions', headers=write_headers(who), json={
                'expected_version': doc['version'], 'operation': operation, **extra}))

        link = dict(assessment_id=source['assessment_id'], assessment_version=source['version'])
        submitted = transition(request, 'submit', worker, **link)
        changed = transition(submitted, 'request_changes', admin, note='합성 검토: 재확인 요청')
        submitted_again = transition(changed, 'submit', worker, **link)
        approved = transition(submitted_again, 'approve', admin)
        params = {'measurement_group': 'verification', 'request_id': request['work_id']}

        def kpi():
            result = checked(client.get('/api/v1/admin/workflow/assessment-metrics', headers=admin, params=params))
            return next(item for item in result['results'] if item['id'] == 8)

        assert kpi()['value'] is None and kpi()['denominator'] == 1
        path = '/api/v1/admin/review-observations'

        def observation(decision, submission, offset):
            start = submission['updated_at']*1000+offset
            return dict(request_id=request['work_id'], decision_version=decision['version'],
                method='manual_observation', evidence_id='synthetic-api-check-'+secrets.token_hex(6),
                coverage_complete=True, segments=[dict(state=state, started_at_ms=start+a, ended_at_ms=start+b)
                    for state, a, b in [('active', 0, 10), ('waiting', 10, 30), ('inactive', 30, 40), ('active', 40, 45)]])

        first = observation(changed, submitted, 0)
        retry_headers = write_headers(admin)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(path, headers=retry_headers, json=first), range(2)))
        first_record = checked(responses[0], 201)
        assert checked(responses[1], 201) == first_record
        assert kpi()['value'] is None
        duplicate = checked(client.post(path, headers=write_headers(admin), json=first), 409)
        assert duplicate['error']['code'] == 'REVIEW_ALREADY_RECORDED'
        second = observation(approved, submitted_again, 100)
        second['coverage_complete'] = False
        second_record = checked(client.post(path, headers=write_headers(admin), json=second), 201)
        assert kpi()['value'] is None
        corrected_body = {**second, 'expected_version': 1, 'coverage_complete': True}
        correction_headers = write_headers(admin)
        corrected = checked(client.put(path+'/'+second_record['work_id'], headers=correction_headers, json=corrected_body))
        assert checked(client.put(path+'/'+second_record['work_id'], headers=correction_headers, json=corrected_body)) == corrected
        checked(client.put(path+'/'+second_record['work_id'], headers=write_headers(admin), json=corrected_body), 409)
        assert kpi()['value'] == 0.03 and kpi()['denominator'] == 1
        checked(client.post(path, headers=write_headers(worker), json=second), 403)
        for suffix in ('', '.csv'):
            checked(client.get(path+suffix, headers=worker, params={'request_id': request['work_id']}), 403)
        records = checked(client.get(path, headers=admin, params={'request_id': request['work_id']}))
        assert len(records['items']) == 2 and records['items'][1]['version'] == 2
        exported = client.get(path+'.csv', headers=admin, params={'request_id': request['work_id']})
        assert exported.status_code == 200
        rows = list(csv.DictReader(io.StringIO(exported.text.lstrip('\ufeff'))))
        assert len(rows) == 2 and sum(int(row['active_ms']) for row in rows) == 30
        assert checked(client.get(source_url, headers=worker)) == source
        assert checked(client.get(route, headers=admin)) == approved
        release = checked(client.get('/service-release'))
        return dict(completed=True, synthetic_verification_only=True, field_effect_proven=False,
            workflow=workflow, request_id=request['work_id'], observation_count=2, correction_version=2,
            concurrent_retry_single_record=True, missing_round_and_incomplete_coverage_null=True,
            repeated_reviews_wait_excluded=True, stale_correction_denied_409=True, worker_denied_403=True,
            json_csv_equal=True, assessment_and_approval_unchanged=True, notifications_sent=False,
            backend_commit=release['running_backend_commit'], frontend_build_id=release['frontend_build_id'])
    finally:
        for value in headers.values():
            checked(client.post('/api/v1/auth/logout', headers=value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', required=True, type=Path)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if (origin.scheme != 'https' or not (origin.hostname or '').endswith('.ts.net') or origin.path
            or origin.username or origin.password or origin.query or origin.fragment or origin.port):
        raise ValueError('Use the existing private HTTPS origin.')
    accounts = json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8'))['accounts']
    if sorted(a['role'] for a in accounts) != ['admin', 'worker']:
        raise ValueError('Existing verification accounts for both roles are required.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as out:
        with httpx.Client(base_url=args.origin, headers={'Origin': args.origin}, trust_env=False, timeout=240) as client:
            result = verify(client, accounts, args.output.parent)
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('{"completed":false,"private_details_redacted":true}')
        raise SystemExit(2)
