import copy
import json

import pytest

from app.candidate_api import digest
from app.search_evidence import capture
from scripts.export_search_evidence import collect_search_evidence, main, read_snapshot


def report():
    actor = 'a' * 64
    return {'selection': {'flow_id': 'assessment', 'purpose': 'verification', 'actor_keys': [actor],
        'window': {'from_ts': 10, 'to_ts': 100, 'flow_version': 'assessment-v3-verification', 'ui_version': 'synthetic-ui'}},
        'events': [{'actor_key': actor, 'attempt_id': 'synthetic-attempt', 'flow_id': 'assessment',
            'flow_version': 'assessment-v3-verification', 'ui_version': 'synthetic-ui',
            'request_id': 'synthetic-request', 'received_at': 50}]}


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_ENABLED', '1')
    monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_DIR', str(tmp_path))
    body = {'contract_version': 'risk-candidates-v1', 'query': 'SYNTHETIC-QUERY',
        'items': [{'rank': 1, 'candidate_id': 'b' * 64}], 'external_references': {},
        'diagnostics': {'documents': [{'rank': 1, 'selected': True}]}}
    body['snapshot_id'] = digest(body)
    assert capture(body, 'synthetic-request') == 'saved'
    return next(tmp_path.glob('*.json'))


def test_exact_request_join_keeps_original_bytes_and_never_scores(snapshot):
    before = snapshot.read_bytes()
    data = report()
    original = copy.deepcopy(data)
    result = collect_search_evidence(data, [snapshot])
    item = result['snapshots'][0]
    assert item['event_link_state'] == 'single_event_attempt'
    assert item['event_attempt_reference']['attempt_id'] == 'synthetic-attempt'
    assert item['snapshot']['response'] == json.loads(before)['response']
    assert not result['quality_scored'] and not result['network_called']
    assert not item['snapshot_authenticity_verified']
    assert data == original and snapshot.read_bytes() == before


@pytest.mark.parametrize('state', ['unlinked', 'ambiguous'])
def test_missing_or_multiple_attempts_are_never_guessed(snapshot, state):
    data = report()
    if state == 'unlinked':
        data['events'][0]['request_id'] = 'different-request'
    else:
        data['events'].append({**data['events'][0], 'attempt_id': 'second-attempt'})
    item = collect_search_evidence(data, [snapshot])['snapshots'][0]
    assert item['event_link_state'] == state
    assert item['event_attempt_reference'] is None


@pytest.mark.parametrize('field,value', [('actor_key', 'c' * 64), ('ui_version', 'other-ui'),
    ('flow_version', 'assessment-v3-other'), ('received_at', 100), ('received_at', True)])
def test_foreign_or_out_of_window_events_rejected(snapshot, field, value):
    data = report()
    data['events'][0][field] = value
    with pytest.raises(ValueError):
        collect_search_evidence(data, [snapshot])


def test_corruption_and_recomputed_outer_hash_cannot_hide_changed_snapshot(snapshot):
    data = json.loads(snapshot.read_bytes())
    data['response']['items'][0]['rank'] = 5
    snapshot.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='hash mismatch'):
        read_snapshot(snapshot)
    data['response_sha256'] = digest(data['response'])
    snapshot.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='identity mismatch'):
        read_snapshot(snapshot)


def test_repeated_snapshot_and_truncation_fail_without_partial_packet(snapshot):
    with pytest.raises(ValueError, match='Repeated request'):
        collect_search_evidence(report(), [snapshot, snapshot])
    snapshot.write_text('{')
    with pytest.raises(ValueError):
        read_snapshot(snapshot)


def test_cli_offline_output_and_redacted_failure(snapshot, tmp_path, capsys):
    telemetry = tmp_path / 'telemetry.json'
    telemetry.write_text(json.dumps(report()))
    destination = tmp_path / 'private-handoff'
    args = ['--telemetry', str(telemetry), '--snapshot', str(snapshot), '--output', str(destination)]
    assert main(args) == 0
    packet = json.loads((destination / 'quality-evidence.json').read_bytes())
    assert packet['contract_version'] == 'private-search-handoff-v1'
    assert packet['telemetry_report_sha256'] == digest_telemetry(telemetry)
    assert main(args) == 2
    printed = capsys.readouterr().out
    assert 'SYNTHETIC-QUERY' not in printed and str(tmp_path) not in printed


def digest_telemetry(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()
