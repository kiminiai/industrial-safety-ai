import copy
import hashlib
import json

import httpx
import pytest

from scripts import export_participant_quality as tool


def snapshot():
    events, attempts, links = [], [], []
    for code, actor, attempt, ui, document in [
            ('T02', 'a'*64, 'first', 'ui-one', 'document-a'),
            ('T02', 'a'*64, 'retry', 'ui-two', None),
            ('T03', 'b'*64, 'other', 'ui-one', 'document-b')]:
        events.append({'participant_code': code, 'actor_key': actor,
            'event_id': 'event-'+attempt, 'attempt_id': attempt, 'flow_id': 'assessment',
            'flow_version': 'assessment-v3-unclassified', 'ui_version': ui,
            'received_at': 100+len(events), 'category': 'participant_account_unverified'})
        attempts.append({k: events[-1][k] for k in (
            'participant_code', 'attempt_id', 'flow_id', 'flow_version', 'ui_version')})
        if document:
            links.append({'participant_code': code, 'actor_key': actor, 'attempt_id': attempt,
                'assessment_id': document, 'assessment_version': 1})
    return {'events_for_review.json': events, 'attempts.json': attempts,
        'assessment_links_review_verified.json': links,
        'summary.json': {'snapshot_kst': '2026-11-20T13:35:00+09:00',
            'review_events': 3, 'all_events': 4, 'automatic_verification_excluded': 1,
            'accounts': [{'participant_code': 'T02', 'events': 2},
                         {'participant_code': 'T03', 'events': 1}]}}


def write_snapshot(folder, values):
    folder.mkdir()
    hashes = {}
    for name, value in values.items():
        raw = json.dumps(value).encode()
        (folder/name).write_bytes(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    (folder/'sha256.json').write_text(json.dumps(hashes))


def test_versions_remain_separate_and_retry_without_a_result_is_retained():
    values = snapshot()
    before = copy.deepcopy(values)
    packets = tool.prepare_packets(values, ['T02', 'T03'])
    assert values == before
    assert len(packets) == 2
    assert sorted(len(p['attempts']) for p in packets) == [1, 2]
    retry = next(a for p in packets for a in p['attempts'] if a['attempt_id'] == 'retry')
    assert retry['result_links'] == []
    assert all(p['actual_human_experiment_verified'] is False for p in packets)


@pytest.mark.parametrize('change', [
    lambda v: v['summary.json'].update(review_events=4),
    lambda v: v['summary.json']['accounts'][0].update(events=1),
    lambda v: v['summary.json'].update(accounts=[v['summary.json']['accounts'][0]]*2),
    lambda v: v['events_for_review.json'][0].update(category='automatic_verification'),
    lambda v: v['events_for_review.json'][1].update(actor_key='b'*64),
    lambda v: v['events_for_review.json'][1].update(event_id='event-first'),
    lambda v: v['events_for_review.json'][0].update(ui_version='different-ui'),
    lambda v: v['attempts.json'].append(copy.deepcopy(v['attempts.json'][0])),
    lambda v: v['assessment_links_review_verified.json'][0].update(actor_key='b'*64),
    lambda v: v['assessment_links_review_verified.json'][0].update(attempt_id='unrelated'),
])
def test_rejects_cohort_contamination_hash_independent_scope_errors(change):
    values = snapshot()
    change(values)
    with pytest.raises(ValueError):
        tool.prepare_packets(values, ['T02', 'T03'])


def test_requires_explicit_roster_and_exact_original_file_hashes(tmp_path):
    folder = tmp_path/'snapshot'
    write_snapshot(folder, snapshot())
    values, hashes = tool.read_snapshot(folder)
    assert len(hashes) == 4
    with pytest.raises(ValueError):
        tool.prepare_packets(values, ['T02'])
    with pytest.raises(ValueError):
        tool.prepare_packets(values, ['T02', 'T02', 'T03'])
    (folder/'attempts.json').write_text('[]')
    with pytest.raises(ValueError, match='hash mismatch'):
        tool.read_snapshot(folder)
    (folder/'sha256.json').write_text('[]')
    with pytest.raises(ValueError, match='hash manifest'):
        tool.read_snapshot(folder)


def test_cli_reads_exact_revisions_and_originals_without_business_posts(tmp_path, monkeypatch, capsys):
    folder, output = tmp_path/'snapshot', tmp_path/'private'
    write_snapshot(folder, snapshot())
    account = tmp_path/'account.json'
    account.write_text(json.dumps({'accounts': [{'username': 'synthetic-dev',
        'password': 'never-print-this-password', 'role': 'developer'}]}))
    calls = []
    def handler(request):
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith('/login'):
            return httpx.Response(200, json={'access_token': 'synthetic-token', 'user': {'role': 'developer'}})
        if path.endswith('/logout'):
            return httpx.Response(200, json={})
        if '/revisions/' in path:
            document = path.split('/')[4]
            return httpx.Response(200, json={'assessment_id': document, 'version': 1,
                'document_state': 'saved' if document.endswith('a') else 'draft',
                'tasks': [{'risk_items': [{'origin_run_id': 'run-'+document}]}]})
        run = path.split('/')[4]
        return httpx.Response(200, json={'run_id': run,
            'contract_version': 'draft-quality-review-v1', 'items': []})
    original_client = httpx.Client
    monkeypatch.setattr(tool.httpx, 'Client', lambda **kwargs:
                        original_client(**kwargs, transport=httpx.MockTransport(handler)))
    args = ['--snapshot', str(folder), '--accounts', str(account),
            '--participant', 'T02', '--participant', 'T03',
            '--origin', 'https://synthetic.invalid', '--output', str(output)]
    assert tool.main(args) == 0
    printed = capsys.readouterr().out
    assert 'never-print-this-password' not in printed and 'synthetic-token' not in printed
    summary = json.loads((output/'summary.json').read_text())
    assert summary['attempts'] == 3 and summary['version_groups'] == 2
    assert summary['revision_states'] == {'saved': 1, 'draft': 1}
    assert summary['original_runs_found'] == 2 and summary['attempts_without_result_link'] == 1
    assert not summary['scores_assigned'] and not summary['model_called']
    first = json.loads((output/'version-01/quality-evidence.json').read_text(encoding='utf-8'))
    assert first['participant_actor_map'] == {'a'*64: 'T02', 'b'*64: 'T03'}
    for name, digest in json.loads((output/'sha256.json').read_text()).items():
        assert hashlib.sha256((output/name).read_bytes()).hexdigest() == digest
    assert all(method == 'GET' for method, path in calls if '/auth/' not in path)
    assert tool.main(args) == 2  # Existing evidence is never overwritten or recollected.
    assert len(calls) == 8


@pytest.mark.parametrize('parent_name,git_marker', [('OneDrive', False), ('repository', True)])
def test_private_destination_boundaries_precede_network(tmp_path, parent_name, git_marker, capsys):
    parent = tmp_path/parent_name
    parent.mkdir()
    if git_marker:
        (parent/'.git').write_text('gitdir: synthetic')
    assert tool.main(['--snapshot', str(tmp_path/'missing'), '--accounts', str(tmp_path/'missing.json'),
        '--participant', 'T02', '--origin', 'https://synthetic.invalid',
        '--output', str(parent/'private')]) == 2
    assert not (parent/'private').exists()
    assert json.loads(capsys.readouterr().out)['private_details_redacted'] is True
