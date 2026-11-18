"""Send labelled synthetic telemetry over team HTTPS and verify ordered aggregation.

Uses existing private verification accounts. Creates no assessment or notification.
Synthetic events remain in their unique verification cohort for reconciliation.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import secrets
import time
from urllib.parse import urlsplit

import httpx

from scripts.check_role_login import checked


def scenario(name, steps, ui, stamp, session):
    return [dict(event_id=f'{session}-{name}-{i}', session_id=session, attempt_id=f'{session}-{name}',
        flow_id='assessment', flow_version='assessment-v3-verification', ui_version=ui,
        step_id=step, step_visit_id=f'{name}-visit-{i}', event_index=i, event_type=kind,
        occurred_at=stamp, elapsed_ms=10, active_ms=5, wait_ms=0,
        outcome='completed' if kind == 'flow_complete' else 'open')
        for i, (step, kind) in enumerate(steps, 1)]


def verify(client, accounts):
    if sorted(account['role'] for account in accounts) != ['admin','developer','worker']:
        raise ValueError('Use exactly one existing private account for each verification role.')
    tokens = {}
    try:
        for account in accounts:
            result = checked(client.post('/api/v1/auth/login', json={
                'username': account['username'], 'password': account['password'], 'role': account['role']}))
            tokens[account['role']] = {'Authorization': 'Bearer ' + result['access_token']}
            assert result['user']['role'] == account['role']
        stamp = int(time.time())
        tag = 'funnel-check-' + secrets.token_hex(6)
        before_ui, after_ui = tag + '-before', tag + '-after'
        normal = [(s, 'step_enter') for s in ['task_input', 'hazard_search', 'draft_review', 'assessment_review']]
        normal += [('assessment_review', 'flow_complete')]
        reversed_path = [normal[1], normal[0], *normal[2:]]
        payload = (scenario('ordered', normal, before_ui, stamp, tag) +
                   scenario('reversed', reversed_path, before_ui, stamp, tag) +
                   scenario('after', normal, after_ui, stamp, tag))
        # Deliver events in reverse arrival order, then retry exactly the same batch.
        batch = {'events': list(reversed(payload))}
        first = checked(client.post('/api/v1/telemetry/events/batch', headers=tokens['worker'], json=batch))
        retry = checked(client.post('/api/v1/telemetry/events/batch', headers=tokens['worker'], json=batch))
        assert first['saved_count'] == len(payload) and first['duplicate_count'] == 0
        assert retry['saved_count'] == 0 and retry['duplicate_count'] == len(payload)
        params = dict(from_ts=stamp-10, to_ts=int(time.time())+10,
                      flow_version='assessment-v3-verification', ui_version=before_ui)
        path = '/api/v1/admin/kpi/funnel'
        checked(client.get(path, headers=tokens['worker'], params=params), 403)
        checked(client.get(path, headers=tokens['admin'], params=params), 403)
        raw_path = '/api/v1/admin/telemetry/events'
        for role in ('admin','worker'):
            checked(client.get(raw_path, headers=tokens[role], params=params),403)
        raw = checked(client.get(raw_path, headers=tokens['developer'], params=params))
        response = client.get(path, headers=tokens['developer'], params=params)
        report = checked(response)
        assert response.headers['cache-control'] == 'no-store'
        summary = report['funnel_summary']
        cohort = summary['cohorts'][0]
        assert summary['counting_version'] == 'ordered-step-entry-v2'
        assert cohort['observed_started_attempts'] == 2
        assert cohort['reported_complete_started_attempts'] == 2
        assert cohort['observed_completed_started_attempts'] == 1
        assert cohort['reported_completions_without_ordered_path'] == 1
        assert [s['reached_attempts'] for s in cohort['steps']] == [2, 1, 1, 1]
        assert len(raw['items']) == 10 and raw['next_after'] is None
        assert checked(client.get(raw_path, headers=tokens['developer'], params=params)) == raw
        expected = {event['event_id']: event for event in payload if event['ui_version'] == before_ui}
        for event in raw['items']:
            assert all(event[k] == v for k, v in expected[event['event_id']].items())
        raw_csv = client.get(raw_path + '.csv', headers=tokens['developer'], params=params)
        assert raw_csv.status_code == 200
        csv_events = list(csv.DictReader(io.StringIO(raw_csv.text.lstrip('\ufeff'))))
        assert {e['event_id'] for e in csv_events} == set(expected)
        comparison = dict(protocol_version='ordered-funnel-verification', before=params,
                          after={**params, 'ui_version': after_ui})
        for role in ('admin','worker'):
            checked(client.post(path+'/compare',headers=tokens[role],json=comparison),403)
        compared = checked(client.post(path + '/compare', headers=tokens['developer'], json=comparison))
        assert compared['before']['reported_completions_without_ordered_path'] == 1
        assert compared['after']['reported_completions_without_ordered_path'] == 0
        exported = client.post(path + '/compare.csv', headers=tokens['developer'], json=comparison)
        assert exported.status_code == 200
        rows = list(csv.DictReader(io.StringIO(exported.text.lstrip('\ufeff'))))
        assert len(rows) == 4 and all(r['counting_version'] == 'ordered-step-entry-v2' for r in rows)
        assert all(r['before_reported_completions_without_ordered_path'] == '1' for r in rows)
        release = checked(client.get('/service-release'))
        return dict(completed=True, synthetic_verification_only=True, events_saved=len(payload),
            reverse_arrival_verified=True, duplicate_retry_verified=True, ordered_path_verified=True,
            reported_completion_preserved=True, raw_events_unchanged=True, raw_csv_verified=True,
            comparison_json_csv_verified=True, worker_denied_403=True, admin_denied_403=True,
            measurement_reader_role='developer',ui_versions=[before_ui, after_ui],
            backend_commit=release['running_backend_commit'], frontend_build_id=release['frontend_build_id'],
            field_effect_proven=False, model_inference_tested=False, assessment_writes=False,
            notifications_sent=False, credentials_printed=False)
    finally:
        for headers in tokens.values():
            checked(client.post('/api/v1/auth/logout', headers=headers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', required=True, type=Path)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--developer-accounts', required=True, type=Path,
                        help='Private file containing exactly one existing developer account; never create or change roles.')
    args = parser.parse_args()
    parsed = urlsplit(args.origin)
    if (parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path
            or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.port):
        raise ValueError('Use the existing team HTTPS origin.')
    accounts = json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8-sig'))['accounts']
    if sorted(a['role'] for a in accounts) != ['admin', 'worker']:
        raise ValueError('Use existing private verification accounts for both roles.')
    developer_accounts=json.loads(args.developer_accounts.read_text(encoding='utf-8-sig'))['accounts']
    if len(developer_accounts)!=1 or developer_accounts[0]['role']!='developer':
        raise ValueError('Use exactly one existing private developer account.')
    accounts += developer_accounts
    # Validate output before creating any verification events.
    with args.output.open('x', encoding='utf-8') as out:
        with httpx.Client(base_url=args.origin, headers={'Origin': args.origin}, trust_env=False, timeout=30) as client:
            result = verify(client, accounts)
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('{"completed":false,"private_details_redacted":true}')
        raise SystemExit(2)
