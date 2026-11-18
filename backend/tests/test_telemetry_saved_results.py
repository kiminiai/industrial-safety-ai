import hashlib

import httpx
import pytest

from app.kpi_compare import Window
from scripts.export_test_telemetry import Selection, collect
from test_access_api import access, auth, draft
from test_export_test_telemetry import account, active_sessions
from test_step_events import event


def assessment_attempt(access, *, complete=True, links=()):
    client, store, _, worker, _, tokens = access
    steps = ['task_input', 'hazard_search', 'draft_review', 'assessment_review']
    for i, step in enumerate(steps + (['assessment_review'] if complete else [])):
        data = event(store, event_id=f'assessment-event-{i}', event_index=i+1,
            flow_id='assessment', flow_version='assessment-v3-verification', ui_version='saved-check-ui',
            step_id=step, step_visit_id=f'assessment-visit-{min(i, 3)}',
            event_type='flow_complete' if i == 4 else 'step_enter',
            outcome='completed' if i == 4 else 'open')
        assert client.post('/api/v1/telemetry/events', json=data, headers=auth(tokens, 'worker')).status_code == 200
    for document in links:
        response = client.post('/api/v1/telemetry/attempt-links', headers=auth(tokens, 'worker'),
            json={'attempt_id': data['attempt_id'], 'assessment_id': document['assessment_id'],
                  'assessment_version': document['version']})
        assert response.status_code == 200
    stamp = int(store.clock())
    return Selection(window=Window(from_ts=stamp-100, to_ts=stamp+100,
        flow_version='assessment-v3-verification', ui_version='saved-check-ui'), flow_id='assessment',
        purpose='verification', actor_keys=[hashlib.sha256(worker['user_id'].encode()).hexdigest()])


@pytest.mark.parametrize('state,complete,expected', [
    ('saved', True, True), ('draft', True, False), ('saved', False, False)])
def test_completion_event_and_linked_document_state_are_checked_separately(access, state, complete, expected):
    document = draft(access[0], access[-1], state)
    selected = assessment_attempt(access, complete=complete, links=[document])
    sessions_before = active_sessions(access[1])
    report = collect(access[0], account(), selected)
    result = report['attempts'][0]['saved_result_check']
    assert result['completion_with_saved_revision'] is expected
    assert result['references'][0]['document_state'] == state
    assert result['state'] == ('saved_revision_verified' if state == 'saved' else 'linked_draft_only')
    assert result['link_basis'] == 'client_declared'
    assert not result['attempt_produced_revision_verified'] and not result['save_in_event_window_verified']
    assert not result['approval_verified'] and result['quality_passed'] is None
    assert 'title' not in result['references'][0]
    assert active_sessions(access[1]) == sessions_before
    current = access[0].get('/api/v1/assessments/' + document['assessment_id'], headers=auth(access[-1])).json()
    assert current == document


def test_reported_completion_without_result_link_is_not_verified(access):
    result = collect(access[0], account(), assessment_attempt(access))['attempts'][0]['saved_result_check']
    assert result['reported_completion'] and result['state'] == 'no_result_link'
    assert not result['completion_with_saved_revision'] and result['references'] == []


def test_draft_link_cannot_use_a_later_saved_revision_as_evidence(access):
    client, _, *_, tokens = access
    document = draft(client, tokens, 'draft')
    selected = assessment_attempt(access, links=[document])
    payload = {'site_id': document['site_id'], 'title': document['title'], 'document_state': 'saved',
        'expected_version': 1, 'tasks': [{'name': '합성 작업', 'risk_items': [{'hazard': '합성 위험'}]}]}
    updated = client.put('/api/v1/assessments/' + document['assessment_id'], json=payload,
        headers={**auth(tokens), 'Idempotency-Key': 'save-revision-two'})
    assert updated.status_code == 200 and updated.json()['version'] == 2
    result = collect(client, account(), selected)['attempts'][0]['saved_result_check']
    assert result['state'] == 'linked_draft_only'
    assert result['references'][0]['assessment_version'] == 1
    assert not result['completion_with_saved_revision']


@pytest.mark.parametrize('fault', ['missing', 'wrong_id', 'wrong_version', 'unknown_state', 'unavailable'])
def test_missing_revision_is_visible_and_wrong_or_unavailable_reads_do_not_pass(access, fault):
    document = draft(access[0], access[-1], 'saved')
    selected = assessment_attempt(access, links=[document])
    before = active_sessions(access[1])
    class Changed:
        def post(self, *args, **kwargs):
            return access[0].post(*args, **kwargs)
        def get(self, *args, **kwargs):
            response = access[0].get(*args, **kwargs)
            if '/revisions/' not in args[0]:
                return response
            value = response.json()
            if fault == 'missing':
                return httpx.Response(404, json={'error': 'missing'}, request=response.request)
            if fault == 'unavailable':
                return httpx.Response(503, json={'error': 'unavailable'}, request=response.request)
            if fault == 'wrong_id': value['assessment_id'] = 'other-document'
            if fault == 'wrong_version': value['version'] += 1
            if fault == 'unknown_state': value['document_state'] = 'unknown'
            return httpx.Response(200, json=value, request=response.request)
    if fault == 'missing':
        result = collect(Changed(), account(), selected)['attempts'][0]['saved_result_check']
        assert result['state'] == 'linked_revision_missing'
        assert not result['completion_with_saved_revision']
    else:
        with pytest.raises((ValueError, AssertionError)):
            collect(Changed(), account(), selected)
    assert active_sessions(access[1]) == before
