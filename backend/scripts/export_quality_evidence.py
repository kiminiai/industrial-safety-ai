"""Private, read-only join of selected telemetry links, frozen revisions and AI originals."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from scripts.check_role_login import checked
from scripts.export_test_telemetry import Selection


def collect_quality(client, account, telemetry):
    selection = Selection.model_validate(telemetry['selection'])
    if selection.flow_id != 'assessment':
        raise ValueError('TBM requires its separate immutable document contract')
    attempts = telemetry['attempts']
    if not isinstance(attempts, list) or len(attempts) > 100:
        raise ValueError('Select at most 100 assessment attempts')
    token = None
    revisions, runs, items, seen = {}, {}, [], set()
    try:
        login = checked(client.post('/api/v1/auth/login', json={k: account[k] for k in ('username', 'password')}))
        token = login['access_token']
        if login['user']['role'] != 'developer':
            raise ValueError('Quality evidence export requires a developer account')
        headers = {'Authorization': 'Bearer ' + token}
        for attempt in attempts:
            identity = (attempt['actor_key'], attempt['attempt_id'])
            if (identity in seen or identity[0] not in selection.actor_keys or
                    any(attempt[k] != expected for k, expected in (
                        ('flow_id', selection.flow_id), ('flow_version', selection.window.flow_version),
                        ('ui_version', selection.window.ui_version)))):
                raise ValueError('Duplicate or unrelated attempt')
            seen.add(identity)
            links = attempt['result_links']
            if not isinstance(links, list) or len(links) > 30:
                raise ValueError('Unexpected result links')
            result = {'actor_key': identity[0], 'attempt_id': identity[1],
                'link_basis': 'client_declared', 'attempt_produced_revision_verified': False,
                'references': [], 'missing_result_link': not bool(links)}
            for link in links:
                did, version = link['assessment_id'], link['assessment_version']
                if not isinstance(did, str) or not did or len(did) > 120 or type(version) is not int or version < 1:
                    raise ValueError('Invalid immutable revision reference')
                key = (did, version)
                if key not in revisions:
                    response = client.get('/api/v1/assessments/' + quote(did, safe='') +
                        '/revisions/' + str(version), headers=headers)
                    revision = None if response.status_code == 404 else checked(response)
                    if revision is not None:
                        if (revision.get('assessment_id') != did or type(revision.get('version')) is not int
                                or revision['version'] != version or revision.get('document_state') not in ('draft', 'saved')):
                            raise ValueError('Revision identity mismatch')
                        for task in revision['tasks']:
                            for risk in task['risk_items']:
                                run_id = risk.get('origin_run_id')
                                if not run_id or run_id in runs:
                                    continue
                                if not isinstance(run_id, str) or len(run_id) > 120:
                                    raise ValueError('Invalid original run reference')
                                response = client.get('/api/v1/drafts/' + quote(run_id, safe='') + '/review', headers=headers)
                                original = None if response.status_code == 404 else checked(response)
                                if original is not None and (original.get('run_id') != run_id or
                                        original.get('contract_version') != 'draft-quality-review-v1'):
                                    raise ValueError('Original run identity mismatch')
                                runs[run_id] = original
                    revisions[key] = revision
                ref = {'assessment_id': did, 'assessment_version': version,
                    'revision': revisions[key], 'revision_missing': revisions[key] is None}
                if ref not in result['references']:
                    result['references'].append(ref)
            items.append(result)
        return {'contract_version': 'quality-evidence-packet-v1', 'selection': selection.model_dump(),
            'attempts': items, 'original_runs': runs, 'business_writes_requested': False,
            'model_called': False, 'quality_passed': None, 'scores_assigned': False,
            'original_search_top5_reconstructed': False, 'participant_identity_verified': False,
            'notice': '생성에 인용된 근거는 최초 검색 Top-5와 다릅니다. 삭제된 전체 위험·실패한 초안은 최종본의 origin_run_id만으로 복원할 수 없습니다. '
                '위험명·문장 유사도만으로 후보 대응/채택/수정/유실을 확정하지 않습니다. 점수·오류 유형은 분석 담당자가 별도 판정합니다.'}
    finally:
        if token:
            checked(client.post('/api/v1/auth/logout', headers={'Authorization': 'Bearer ' + token}))


def write_quality(packet, destination):
    destination = Path(destination).resolve()
    if any((p / '.git').exists() for p in (destination, *destination.parents)):
        raise ValueError('Private source text must be saved outside Git checkouts')
    destination.mkdir(parents=True, exist_ok=False)
    payload = json.dumps(packet, ensure_ascii=False, indent=2).encode('utf-8')
    (destination / 'quality-evidence.json').write_bytes(payload)
    (destination / 'sha256.json').write_text(json.dumps({
        'quality-evidence.json': hashlib.sha256(payload).hexdigest()}), encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('accounts', 'telemetry', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--origin', required=True)
    args = parser.parse_args(argv)
    origin = urlsplit(args.origin)
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
            or origin.path not in ('', '/') or origin.query or origin.fragment):
        parser.error('Use an explicitly selected HTTPS origin without credentials/path')
    try:
        destination = args.output.resolve()
        if destination.exists() or any((p / '.git').exists() for p in (destination, *destination.parents)):
            raise ValueError('Use a new private destination outside Git')
        account = next(a for a in json.loads(args.accounts.read_text(encoding='utf-8-sig'))['accounts']
            if a['role'] == 'developer')
        telemetry_bytes = args.telemetry.read_bytes()
        telemetry = json.loads(telemetry_bytes.decode('utf-8-sig'))
        with httpx.Client(base_url=args.origin.rstrip('/'), headers={'Origin': args.origin.rstrip('/')},
                trust_env=False, follow_redirects=False, timeout=60) as client:
            packet = collect_quality(client, account, telemetry)
        packet['telemetry_report_sha256'] = hashlib.sha256(telemetry_bytes).hexdigest()
        write_quality(packet, destination)
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AssertionError, httpx.HTTPError):
        print(json.dumps({'completed': False, 'private_details_redacted': True}))
        return 2
    print(json.dumps({'completed': True, 'attempts': len(packet['attempts']),
        'original_runs': len(packet['original_runs']), 'quality_scored': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
