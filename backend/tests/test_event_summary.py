from test_access_api import access
from test_step_events import event, query
from test_event_batch import batch


ROUTE = '/api/v1/admin/telemetry/events/summary'


def test_summary_uses_last_index_not_arrival_or_sum_and_retries(access):
    base = event(access[1])
    items = [base,
        {**base, 'event_id': 'page', 'event_index': 2, 'event_type': 'page_enter',
         'page_id': 'assessment_input', 'elapsed_ms': 1000, 'active_ms': 700},
        {**base, 'event_id': 'click', 'event_index': 3, 'event_type': 'button_click',
         'page_id': 'assessment_input', 'target': 'search_hazards',
         'elapsed_ms': 2000, 'active_ms': 1000},
        {**base, 'event_id': 'last', 'event_index': 5, 'event_type': 'step_exit',
         'outcome': 'unknown', 'elapsed_ms': 4000, 'active_ms': 2000, 'wait_ms': 500},
        {**base, 'event_id': 'late', 'event_index': 4, 'event_type': 'step_progress',
         'elapsed_ms': 5000, 'active_ms': 3000}]
    assert batch(access, items).status_code == 200
    assert batch(access, items).json()['saved_count'] == 0
    response = query(access, route=ROUTE)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    data = response.json()
    row = data['items'][0]
    assert row['visit_count'] == 1 and row['event_count'] == 5
    assert row['reported_elapsed_ms'] == 4000
    assert row['reported_active_ms'] == 2000 and row['reported_wait_ms'] == 500
    assert row['page_id'] == 'assessment_input' and row['click_count'] == 1
    assert data['buttons'][0]['target'] == 'search_hazards'
    assert data['buttons'][0]['click_count'] == 1
    assert data['automatic_dropout_inference'] is False
    assert data['clicks_are_successes'] is False
    assert data['legacy_visits_included'] is False
    assert 'user_id' not in row and 'attempt_id' not in row


def test_summary_separates_versions_and_visits_and_owners(access):
    base = event(access[1], elapsed_ms=1000, active_ms=600)
    assert batch(access, [base]).status_code == 200
    assert batch(access, [base], who='other').status_code == 200
    assert batch(access, [{**base, 'event_id': 'v2', 'attempt_id': 'second',
                           'ui_version': 'new-ui'}]).status_code == 200
    data = query(access, route=ROUTE, ui_version=base['ui_version']).json()
    assert len(data['items']) == 1
    assert data['items'][0]['visit_count'] == 2
    assert data['items'][0]['reported_elapsed_ms'] == 2000
    assert data['items'][0]['page_id'] is None and data['buttons'] == []
    assert query(access, route=ROUTE, flow_id='tbm').json()['items'] == []
    assert query(access, route=ROUTE, flow_version='other').json()['items'] == []


def test_summary_receipt_window_uses_observed_latest_and_labels_partial_time(access):
    stamp = int(access[1].clock())
    access[1].clock = lambda: stamp
    first = event(access[1], elapsed_ms=7000, active_ms=3000)
    assert batch(access, [first]).status_code == 200
    access[1].clock = lambda: stamp + 10
    last = {**first, 'event_id': 'later', 'event_index': 2,
            'event_type': 'step_progress', 'elapsed_ms': 15000}
    assert batch(access, [last]).status_code == 200
    data = query(access, route=ROUTE, from_ts=stamp, to_ts=stamp+1).json()
    assert data['items'][0]['reported_elapsed_ms'] == 7000
    assert data['items'][0]['event_count'] == 1
    assert data['durations_may_include_time_before_window'] is True
    assert data['duration_basis'] == 'last_event_index_per_visit_in_window'


def test_summary_auth_range_and_empty(access):
    assert query(access, route=ROUTE, who='worker').status_code == 403
    assert query(access, route=ROUTE, from_ts=0, to_ts=32*86400).status_code == 422
    assert query(access, route=ROUTE, from_ts=100, to_ts=100).status_code == 422
    result = query(access, route=ROUTE).json()
    assert result['items'] == [] and result['buttons'] == []
