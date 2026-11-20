"""Join an explicitly selected frozen participant snapshot to stored AI originals (GET only)."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx

from scripts.export_quality_evidence import collect_quality, write_quality
from scripts.export_test_telemetry import Selection

SOURCES = ('summary.json', 'events_for_review.json', 'attempts.json',
           'assessment_links_review_verified.json')


def read_snapshot(folder):
    folder = Path(folder)
    manifest = json.loads((folder/'sha256.json').read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict):
        raise ValueError('Expected a snapshot hash manifest')
    values, hashes = {}, {}
    for name in SOURCES:
        raw = (folder/name).read_bytes()
        if len(raw) > 8*1024*1024:
            raise ValueError('Snapshot input is too large')
        digest = hashlib.sha256(raw).hexdigest()
        if manifest.get(name) != digest:
            raise ValueError('Snapshot hash mismatch')
        values[name] = json.loads(raw.decode('utf-8-sig'))
        hashes[name] = digest
    return values, hashes


def prepare_packets(values, participants):
    if (not participants or len(set(participants)) != len(participants) or
            any(not re.fullmatch(r'T[0-9]{2}', p) for p in participants)):
        raise ValueError('Select explicit unique participant codes')
    allowed = set(participants)
    events = values['events_for_review.json']
    summary = values['summary.json']
    if (not isinstance(events, list) or not 0 < len(events) <= 50000 or
            len(events) != summary['review_events'] or
            summary['all_events'] != len(events)+summary['automatic_verification_excluded']):
        raise ValueError('Snapshot counts disagree')
    if {e['participant_code'] for e in events} != allowed:
        raise ValueError('Snapshot participant scope differs from the selected roster')
    identities, actors, by_attempt = set(), {}, defaultdict(list)
    for event in events:
        code, actor = event['participant_code'], event['actor_key']
        if (event['category'] != 'participant_account_unverified' or
                not isinstance(actor, str) or not re.fullmatch(r'[0-9a-f]{64}', actor)):
            raise ValueError('Only the frozen unverified participant account cohort is supported')
        identity = (actor, event['event_id'])
        if identity in identities:
            raise ValueError('Duplicate event identity')
        identities.add(identity)
        if code in actors and actors[code] != actor:
            raise ValueError('One participant code maps to multiple actors')
        actors[code] = actor
        if event['flow_id'] == 'assessment':
            by_attempt[(code, event['attempt_id'])].append(event)
    if len(set(actors.values())) != len(actors):
        raise ValueError('Participant codes share an actor')
    accounts = summary['accounts']
    if (len(accounts) != len(allowed) or {r['participant_code'] for r in accounts} != allowed):
        raise ValueError('Summary roster differs from the selected participants')
    for row in accounts:
        if row['participant_code'] not in allowed or row['events'] != sum(
                e['participant_code'] == row['participant_code'] for e in events):
            raise ValueError('Participant event counts disagree')
    attempts = values['attempts.json']
    selected = [a for a in attempts if a['flow_id'] == 'assessment']
    keys = [(a['participant_code'], a['attempt_id']) for a in selected]
    if len(keys) != len(set(keys)) or set(keys) != set(by_attempt):
        raise ValueError('Assessment attempts differ from the frozen events')
    links = defaultdict(list)
    for link in values['assessment_links_review_verified.json']:
        key = (link['participant_code'], link['attempt_id'])
        if key not in by_attempt or link['actor_key'] != actors[key[0]]:
            raise ValueError('Result link is outside the selected actor/attempt scope')
        value = {'assessment_id': link['assessment_id'],
                 'assessment_version': link['assessment_version']}
        if (not isinstance(value['assessment_id'], str) or not value['assessment_id'] or
                type(value['assessment_version']) is not int or value['assessment_version'] < 1):
            raise ValueError('Invalid frozen revision reference')
        if value in links[key]:
            raise ValueError('Duplicate result reference')
        links[key].append(value)
    groups = defaultdict(list)
    group_events = defaultdict(list)
    for attempt in selected:
        key = (attempt['participant_code'], attempt['attempt_id'])
        version = (attempt['flow_version'], attempt['ui_version'])
        rows = by_attempt[key]
        if any((e['flow_version'], e['ui_version']) != version for e in rows):
            raise ValueError('An attempt crosses UI or flow versions; do not split it silently')
        groups[version].append({'actor_key': actors[key[0]], 'attempt_id': key[1],
            'flow_id': 'assessment', 'flow_version': version[0], 'ui_version': version[1],
            'participant_code': key[0], 'result_links': links[key]})
        group_events[version].extend(rows)
    packets = []
    for version, group in sorted(groups.items()):
        rows = group_events[version]
        times = [e['received_at'] for e in rows]
        if any(type(t) is not int for t in times):
            raise ValueError('Use original integer server receipt timestamps')
        selection = Selection(window={'from_ts': min(times), 'to_ts': max(times)+1,
            'flow_version': version[0], 'ui_version': version[1]}, flow_id='assessment',
            purpose='participant_test', actor_keys=sorted({a['actor_key'] for a in group}))
        packets.append({'selection': selection.model_dump(), 'attempts': group,
            'actual_human_experiment_verified': False, 'source': 'frozen_review_account_snapshot'})
    if not packets:
        raise ValueError('No assessment attempts in this snapshot')
    return packets


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True, type=Path)
    parser.add_argument('--accounts', required=True, type=Path)
    parser.add_argument('--participant', action='append', required=True)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        origin = urlsplit(args.origin)
        if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
                or origin.path not in ('', '/') or origin.query or origin.fragment):
            raise ValueError('Select an explicit HTTPS origin')
        output = args.output.resolve()
        if (output.exists() or any(p.lower().startswith('onedrive') for p in output.parts) or
                any((p/'.git').exists() for p in (output, *output.parents))):
            raise ValueError('Use a new private destination outside Git and OneDrive')
        values, hashes = read_snapshot(args.snapshot)
        packets = prepare_packets(values, args.participant)
        account = next(a for a in json.loads(args.accounts.read_text(encoding='utf-8-sig'))['accounts']
                       if a['role'] == 'developer')
        methods = Counter()
        def audit(request):
            if request.method != 'GET' and not (request.method == 'POST' and request.url.path in (
                    '/api/v1/auth/login', '/api/v1/auth/logout')):
                raise ValueError('Business writes and model calls are forbidden')
            methods[request.method] += 1
        collected = []
        with httpx.Client(base_url=args.origin.rstrip('/'), headers={'Origin': args.origin.rstrip('/')},
                trust_env=False, follow_redirects=False, timeout=60,
                event_hooks={'request': [audit]}) as client:
            for telemetry in packets:
                packet = collect_quality(client, account, telemetry)
                packet.update(source_snapshot_hashes=hashes,
                              source_snapshot_kst=values['summary.json']['snapshot_kst'],
                              participant_actor_map={a['actor_key']: a['participant_code']
                                                     for a in telemetry['attempts']})
                collected.append(packet)
        references = [r for p in collected for a in p['attempts'] for r in a['references']]
        runs = {key: value for p in collected for key, value in p['original_runs'].items()}
        result = {'completed': True, 'participants': len(args.participant),
            'attempts': sum(len(p['attempts']) for p in collected), 'version_groups': len(collected),
            'frozen_references': len(references),
            'revision_states': dict(Counter(r['revision']['document_state'] if r['revision'] else 'missing'
                                            for r in references)),
            'original_runs_found': sum(v is not None for v in runs.values()),
            'original_runs_missing': sum(v is None for v in runs.values()),
            'attempts_without_result_link': sum(a['missing_result_link'] for p in collected for a in p['attempts']),
            'request_methods': dict(methods), 'scores_assigned': False,
            'business_writes_requested': False, 'model_called': False,
            'actual_human_experiment_verified': False, 'source_snapshot_hashes': hashes}
        output.mkdir(parents=True, exist_ok=False)
        for index, packet in enumerate(collected, 1):
            write_quality(packet, output/f'version-{index:02d}')
        (output/'summary.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        (output/'README.txt').write_text(
            '비공개 품질 검토 원안입니다. 기업 문장·작성자 정보가 포함될 수 있습니다. 공개 Git/Discord/Drive 업로드 금지.\n'
            '해시 검증된 스냅샷의 평가표 시도만 버전별로 구분하고 불변 저장본·원래 AI 제안/인용을 조회했습니다.\n'
            '원안·결과 연결 없음은 미확인으로 보존합니다. 사람 수행·시간 범위·안전성·품질 점수는 확정하지 않습니다.\n'
            '인용 근거는 최초 검색 Top5가 아닙니다. 문장 유사도로 후보 채택/수정/삭제를 자동 판정하지 않습니다.\n',
            encoding='utf-8')
        output_hashes = {p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in sorted(output.rglob('*')) if p.is_file()}
        (output/'sha256.json').write_text(json.dumps(output_hashes, indent=2), encoding='utf-8')
        print(json.dumps({k: v for k, v in result.items() if k != 'source_snapshot_hashes'}))
        return 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AssertionError, httpx.HTTPError):
        print(json.dumps({'completed': False, 'private_details_redacted': True}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
