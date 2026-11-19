"""Read-only private search evidence handoff; no network, reconstruction or scoring."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

from app.candidate_api import digest
from app.search_evidence import MAX_BYTES
from scripts.export_test_telemetry import Selection
from scripts.export_quality_evidence import write_quality


def read_snapshot(path):
    path = Path(path)
    if path.is_symlink() or path.stat().st_size > MAX_BYTES + 65536:
        raise ValueError('Invalid snapshot file')
    packet = json.loads(path.read_bytes())
    if (packet.get('contract_version') != 'private-search-evidence-v1'
            or packet.get('quality_scored') is not False
            or packet.get('participant_identity_verified') is not False):
        raise ValueError('Invalid snapshot contract')
    request_id = packet.get('request_id')
    if not isinstance(request_id, str) or not request_id or len(request_id) > 200:
        raise ValueError('Invalid request reference')
    stamp = datetime.fromisoformat(packet['captured_at'])
    if stamp.utcoffset() is None:
        raise ValueError('Snapshot time must include timezone')
    result = packet['response']
    if not isinstance(result, dict) or result.get('contract_version') != 'risk-candidates-v1':
        raise ValueError('Not a risk candidate response')
    if digest(result) != packet.get('response_sha256'):
        raise ValueError('Snapshot response hash mismatch')
    content = {k: v for k, v in result.items() if k != 'snapshot_id'}
    if digest(content) != result.get('snapshot_id'):
        raise ValueError('Search snapshot identity mismatch')
    return packet


def collect_search_evidence(telemetry, paths):
    selection = Selection.model_validate(telemetry['selection'])
    if selection.flow_id != 'assessment' or not 1 <= len(paths) <= 100:
        raise ValueError('Select 1 to 100 assessment snapshots')
    events = telemetry['events']
    if not isinstance(events, list) or len(events) > 50000:
        raise ValueError('Invalid event selection')
    references = {}
    for event in events:
        if (event['actor_key'] not in selection.actor_keys or
                (event['flow_id'], event['flow_version'], event['ui_version']) !=
                (selection.flow_id, selection.window.flow_version, selection.window.ui_version)
                or type(event.get('received_at')) is not int
                or not selection.window.from_ts <= event['received_at'] < selection.window.to_ts):
            raise ValueError('Event outside selected cohort')
        if not isinstance(event.get('attempt_id'), str) or not event['attempt_id']:
            raise ValueError('Invalid attempt reference')
        rid = event.get('request_id')
        if rid:
            references.setdefault(rid, set()).add((event['actor_key'], event['attempt_id']))
    snapshots, seen = [], set()
    for path in paths:
        packet = read_snapshot(path)
        rid = packet['request_id']
        if rid in seen:
            raise ValueError('Repeated request snapshot; select exact originals')
        seen.add(rid)
        matches = references.get(rid, set())
        state = 'single_event_attempt' if len(matches) == 1 else 'ambiguous' if matches else 'unlinked'
        snapshots.append({'snapshot': packet, 'event_link_state': state,
            'event_attempt_reference': dict(zip(('actor_key', 'attempt_id'), next(iter(matches))))
                if len(matches) == 1 else None,
            'participant_identity_verified': False, 'snapshot_authenticity_verified': False})
    return {'contract_version': 'private-search-handoff-v1', 'selection': selection.model_dump(),
        'snapshots': snapshots, 'quality_scored': False, 'network_called': False,
        'link_basis': 'exact_request_id_in_selected_client_events',
        'notice': 'Hash checks detect changed bytes, not source authenticity. Unlinked/ambiguous requests are not assigned to an attempt. No human relevance or participant identity is inferred.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--telemetry', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        raw = args.telemetry.read_bytes()
        packet = collect_search_evidence(json.loads(raw), args.snapshot)
        packet['telemetry_report_sha256'] = hashlib.sha256(raw).hexdigest()
        write_quality(packet, args.output)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        print(json.dumps({'completed': False, 'private_details_redacted': True}))
        return 2
    print(json.dumps({'completed': True, 'snapshots': len(packet['snapshots']), 'quality_scored': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
