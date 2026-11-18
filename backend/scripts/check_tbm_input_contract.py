"""Verify TBM input/version contracts with labelled synthetic records only.

Uses existing private role accounts. Leaves labelled test documents for audit,
never sends reminders or invokes a model, never edits existing business records.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

import httpx

from scripts.check_role_login import checked, write_headers


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def verify(client, headers, role):
    name = '[TBM 입력 합성 검증] '+secrets.token_hex(6)
    site = checked(client.post('/api/v1/sites', headers=write_headers(headers), json={'name': name}), 201)
    source = checked(client.post('/api/v1/assessments', headers=write_headers(headers), json={
        'site_id': site['site_id'], 'title': name, 'document_state': 'saved',
        'tasks': [{'name': '합성 작업', 'risk_items': [{'hazard': '합성 위험'}]}]}), 201)
    source_url = '/api/v1/assessments/'+source['assessment_id']
    before_source = checked(client.get(source_url, headers=headers))
    payload = {'site_id': site['site_id'], 'title': name, 'work_date': '2026-11-18',
        'work_text': '  합성 입력 🙂\n줄바꿈과 공백 유지  ', 'prepared_by': '합성 담당',
        'weather': '  수기 날씨\n자동 조회 아님 ', 'company_rules': '합성 회사 기준\n원문 유지',
        'work_plan': '합성 작업계획\t보존', 'changes': '', 'additional_notes': None,
        'reference_chunk_ids': [],
        'assessment_reference': {'assessment_id': source['assessment_id'], 'version': 1}}
    base = '/api/v1/tbm/preparations'
    create_headers = write_headers(headers)
    first = checked(client.post(base, headers=create_headers, json=payload), 201)
    assert first['input'] == payload and first['version'] == 1
    assert checked(client.post(base, headers=create_headers, json=payload), 201) == first
    checked(client.post(base, headers=create_headers, json={**payload, 'title': name+' changed'}), 409)
    route = base+'/'+first['tbm_id']
    assert checked(client.get(route+'/revisions/1', headers=headers)) == first
    changed = copy.deepcopy(payload)
    changed.update(prepared_by=None, weather='', company_rules=None, work_plan='',
                   changes='합성 변경 사항\n직접 입력', additional_notes='합성 메모 🙂')
    update_headers = write_headers(headers)
    updated = checked(client.put(route, headers=update_headers, json={**changed, 'expected_version': 1}))
    assert updated['input'] == changed and updated['version'] == 2
    assert checked(client.put(route, headers=update_headers, json={**changed, 'expected_version': 1})) == updated
    checked(client.put(route, headers=write_headers(headers), json={**payload, 'expected_version': 1}), 409)
    assert checked(client.get(route+'/revisions/1', headers=headers)) == first
    assert checked(client.get(route+'/revisions/2', headers=headers)) == updated

    invalid = [{'title': ' '}, {'work_text': '\x00'}, {'work_date': '2026-02-30'},
        {'work_date': '2026-1-01'}, {'unexpected_field': 'not accepted'},
        {'reference_chunk_ids': ['duplicate', 'duplicate']},
        {'assessment_reference': {'assessment_id': source['assessment_id'], 'version': True}},
        {'assessment_reference': {'assessment_id': source['assessment_id'], 'version': 999999}}]
    for field, limit in [('prepared_by',100), ('weather',1000), ('company_rules',5000),
                         ('work_plan',5000), ('changes',3000), ('additional_notes',3000)]:
        invalid += [{field: 'x'*(limit+1)}, {field: '\x00'}]
    for change in invalid:
        checked(client.post(base, headers=write_headers(headers), json={**payload, **change}), 422)
    other = checked(client.post('/api/v1/sites', headers=write_headers(headers), json={'name': name+' other'}), 201)
    checked(client.post(base, headers=write_headers(headers), json={**payload, 'site_id': other['site_id']}), 422)
    # Invalid requests and stale updates cannot change the already stored snapshot.
    assert checked(client.get(route, headers=headers)) == updated
    assert digest(checked(client.get(source_url, headers=headers))) == digest(before_source)
    listed = checked(client.get(base, headers=headers, params={
        'site_id': site['site_id'], 'date_from': payload['work_date'], 'date_to': payload['work_date']}))
    assert any(d['tbm_id'] == first['tbm_id'] for d in listed['items'])
    checked(client.get(route+'/revisions/999999', headers=headers), 404)
    assert all(not d[k] for d in (first, updated) for k in
               ['attendance_recorded', 'measures_verified', 'model_generated', 'automatic_weather'])
    return {'role': role, 'passed': True, 'input_fields_preserved': True,
        'null_empty_unicode_multiline_preserved': True, 'immutable_versions_verified': 2,
        'create_and_update_replay_verified': True, 'key_and_stale_conflicts_rejected': True,
        'invalid_inputs_rejected': len(invalid)+1, 'source_assessment_unchanged': True,
        'synthetic_test_documents_created': True, 'existing_documents_modified': False,
        'model_invoked': False, 'notifications_sent': False, 'real_training_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', type=Path, required=True)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    p = urlsplit(args.origin)
    if (p.scheme != 'https' or not (p.hostname or '').endswith('.ts.net') or p.path
            or p.username or p.query or p.fragment or p.port):
        raise ValueError('Use team HTTPS origin')
    args.output_dir.mkdir(parents=True, exist_ok=False)
    accounts = json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8-sig'))['accounts']
    if sorted(a['role'] for a in accounts) != ['admin', 'worker']:
        raise ValueError('Use exactly one private verification account per role')
    tokens = {}; results = []
    with httpx.Client(base_url=args.origin, headers={'Origin':args.origin}, timeout=45, trust_env=False) as client:
        caps = checked(client.get('/api/v1/capabilities'))
        assert caps['storage'] == 'mysql' and caps['user_access']['workflow_enforced']
        try:
            for account in accounts:
                login = checked(client.post('/api/v1/auth/login', json={k:account[k] for k in ('username','password','role')}))
                tokens[account['role']] = {'Authorization':'Bearer '+login['access_token']}
                assert login['user']['role'] == account['role']
                results.append(verify(client, tokens[account['role']], account['role']))
        finally:
            for headers in tokens.values():
                checked(client.post('/api/v1/auth/logout', headers=headers))
        for headers in tokens.values():
            checked(client.get('/api/v1/auth/me', headers=headers), 401)
    proof = {'passed': True, 'actual_https_mysql': True, 'backend_commit':caps['backend_commit'],
             'roles':results, 'sessions_logged_out':True, 'confidential_values_in_report':False,
             'frontend_or_analysis_modified':False, 'browser_ui_tested':False}
    (args.output_dir/'verification.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(proof, ensure_ascii=False))


if __name__ == '__main__':
    main()
