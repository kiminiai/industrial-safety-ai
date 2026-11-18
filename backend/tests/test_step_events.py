import csv
import io
from sqlalchemy import select, func
from app.access_store import events, AccessStore
from app.access_backup import snapshot, restore_empty, digest
from test_access_api import access, auth


def event(store, **changes):
    return dict(event_id='event-001', session_id='session-001', attempt_id='attempt-001',
                flow_id='assessment', flow_version='assessment-v1', ui_version='5e29e44',
                step_id='a', step_visit_id='visit-a-001', event_index=1,
                event_type='step_enter', occurred_at=int(store.clock()),
                elapsed_ms=0, active_ms=0, outcome='open') | changes


def send(access, who='worker', **changes):
    client, store, _, _, _, tokens = access
    return client.post('/api/v1/telemetry/events', json=event(store, **changes), headers=auth(tokens, who))


def query(access, route='/api/v1/admin/telemetry/events', who='developer', **changes):
    client, store, _, _, _, tokens = access
    now = int(store.clock())
    return client.get(route, params=dict(from_ts=now-100, to_ts=now+100) | changes,
                      headers=auth(tokens, who))


def test_event_retries_conflicts_and_attempt_identity(access):
    stamp=int(access[1].clock())
    access[1].clock=lambda:stamp
    assert send(access).status_code == 200
    assert send(access).json()['duplicate'] is True
    for changes in [dict(active_ms=1, elapsed_ms=1),
                    dict(event_id='event-002'),
                    dict(event_id='event-002', event_index=2, ui_version='changed'),
                    dict(event_id='event-002', event_index=2, step_id='b')]:
        assert send(access, **changes).status_code == 409
    assert send(access, event_id='event-003', event_index=3, step_id='c', step_visit_id='visit-c').status_code == 200
    # Network reorder must not drop a valid earlier event.
    assert send(access, event_id='event-002', event_index=2, step_id='b', step_visit_id='visit-b').status_code == 200
    assert send(access, who='other').status_code == 200
    with access[1].engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar() == 4


def test_validation_auth_and_no_automatic_dropout(access):
    client, store, _, _, other, tokens = access
    assert client.post('/api/v1/telemetry/events', json=event(store)).status_code == 401
    for changes in [dict(user_id=other['user_id']), dict(active_ms=1), dict(event_index=True),
                    dict(step_id='/raw/path'), dict(session_id='=1+1'), dict(outcome='abandoned'),
                    dict(wait_ms=1), dict(error_code='raw private message'),
                    dict(event_type='flow_complete'), dict(occurred_at=int(store.clock())+301),
                    dict(occurred_at=int(store.clock())-32*86400), dict(elapsed_ms=86400001)]:
        assert send(access, **changes).status_code == 422
    assert send(access).status_code == 200
    assert query(access, who='worker').status_code == 403
    result = query(access).json()
    assert result['automatic_dropout_inference'] is False
    assert result['items'][0]['outcome'] == 'open'
    assert 'user_id' not in result['items'][0]
    assert 'payload_hash' not in result['items'][0]


def test_pagination_versions_csv_and_cumulative_durations(access):
    assert send(access).status_code == 200
    assert send(access, event_id='event-002', event_index=2, event_type='step_progress',
                elapsed_ms=10000, active_ms=7000, wait_ms=5000, request_id='req-001').status_code == 200
    assert send(access, event_id='event-003', event_index=3, event_type='step_complete',
                outcome='completed', elapsed_ms=20000, active_ms=12000).status_code == 200
    first = query(access, limit=2).json()
    assert len(first['items']) == 2 and first['next_after'] is not None
    assert first['items'][1]['wait_ms'] == 5000
    assert first['items'][1]['request_id'] == 'req-001'
    second = query(access, after=first['next_after'], limit=2).json()
    assert len(second['items']) == 1 and second['next_after'] is None
    assert second['items'][0]['active_ms'] == 12000
    assert first['durations_are_cumulative_per_step_visit'] is True
    assert query(access, ui_version='different').json()['items'] == []
    response = query(access, route='/api/v1/admin/telemetry/events.csv', limit=2)
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['x-next-after'] == str(first['next_after'])
    csv_rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    assert len(csv_rows) == 2 and csv_rows[0]['ui_version'] == '5e29e44'
    assert query(access, from_ts=1, to_ts=1).status_code == 422
    assert query(access, from_ts=0, to_ts=32*86400).status_code == 422


def test_events_backup_restore_and_legacy_compatibility(access, tmp_path):
    assert send(access).status_code == 200
    data = snapshot(access[1])
    target = AccessStore('sqlite:///'+str(tmp_path/'restore.sqlite'), test=True)
    try:
        target.initialize()
        result = restore_empty(target, data)
        assert result['tables']['service_step_events'] == 1
    finally:
        target.engine.dispose()
    from app.access_backup import validate
    for absent in [('service_step_events',), ('service_step_events', 'service_tbm_input_drafts')]:
        legacy = {**data, 'tables': {k:v for k,v in data['tables'].items() if k not in absent}}
        legacy['sha256'] = digest({k:v for k,v in legacy.items() if k!='sha256'})
        assert validate(legacy)['service_step_events'] == []


# Measurement administration is now developer-only; normal actor collection remains unchanged.
from test_access_api import auth as _role_auth
def auth(tokens,name="developer"):
    return _role_auth(tokens,name)
