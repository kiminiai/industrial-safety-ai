"""Site retries cannot create duplicates or undo later edits."""
import pytest
from sqlalchemy import event, select, func
from app import tables as t
from app.models import SiteInput
from app.repository import Repository


def test_site_retry_replays_creation_without_reverting_a_later_edit(client):
    headers = {'Idempotency-Key':'site-create-retry-001'}
    body = {'name':'합성 현장', 'location':'합성 위치'}
    first = client.post('/api/v1/sites', headers=headers, json=body)
    assert first.status_code == 201
    site = first.json()
    changed = client.put('/api/v1/sites/' + site['site_id'], json={
        'name':'수정된 합성 현장', 'location':None,
        'expected_name':site['name'], 'expected_location':site['location']})
    assert changed.status_code == 200
    replay = client.post('/api/v1/sites', headers=headers, json=body)
    assert replay.status_code == 201 and replay.json() == site
    assert client.get('/api/v1/sites/' + site['site_id']).json() == changed.json()
    assert client.get('/api/v1/sites').json()['total'] == 1


@pytest.mark.parametrize('change',[{'name':'다른 현장'}, {'location':'다른 위치'}, {'location':''}])
def test_reused_key_with_changed_content_conflicts(client, change):
    headers = {'Idempotency-Key':'site-conflict-001'}
    body = {'name':'합성 현장', 'location':None}
    assert client.post('/api/v1/sites', headers=headers, json=body).status_code == 201
    response = client.post('/api/v1/sites', headers=headers, json={**body, **change})
    assert response.status_code == 409 and response.json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    assert client.get('/api/v1/sites').json()['total'] == 1


def test_optional_key_keeps_old_clients_and_different_requests_independent(client):
    body = {'name':'합성 현장'}
    rows = [client.post('/api/v1/sites', json=body).json() for _ in range(2)]
    for key in ('CaseKey-123','casekey-123'):
        rows.append(client.post('/api/v1/sites', json=body, headers={'Idempotency-Key':key}).json())
    assert len({row['site_id'] for row in rows}) == 4
    caps = client.get('/api/v1/capabilities').json()['site_create']
    assert caps['idempotency_key'] == 'optional' and caps['replay'] == 'original_response'


def test_default_null_and_normalized_input_are_the_same_request(client):
    headers = {'Idempotency-Key':'site-normalized-001'}
    first = client.post('/api/v1/sites', headers=headers, json={'name':' 합성 현장 '})
    replay = client.post('/api/v1/sites', headers=headers, json={'name':'합성 현장','location':None})
    assert first.status_code == replay.status_code == 201 and first.json() == replay.json()


@pytest.mark.parametrize('key',['','short','spaces in key','x'*101,'bad/key-0001'])
def test_invalid_keys_do_not_write(client, key):
    response = client.post('/api/v1/sites', headers={'Idempotency-Key':key}, json={'name':'합성 현장'})
    assert response.status_code == 422 and response.json()['error']['code'] == 'INVALID_REQUEST_KEY'
    assert client.get('/api/v1/sites').json()['total'] == 0


def test_site_insert_failure_rolls_back_request_reservation(client):
    db = client.app.state.repository.db
    repo = Repository(db)
    def fail_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith('INSERT INTO sites'):
            raise RuntimeError('Synthetic insert failure')
    event.listen(db.engine, 'before_cursor_execute', fail_insert)
    try:
        with pytest.raises(RuntimeError, match='Synthetic insert failure'):
            repo.create_site(SiteInput(name='합성 현장'), 'site-rollback-001')
    finally:
        event.remove(db.engine, 'before_cursor_execute', fail_insert)
    with db.session() as connection:
        assert connection.execute(select(func.count()).select_from(t.sites)).scalar() == 0
        assert connection.execute(select(func.count()).select_from(t.idempotency_keys)).scalar() == 0
    first = repo.create_site(SiteInput(name='합성 현장'), 'site-rollback-001')
    assert repo.create_site(SiteInput(name='합성 현장'), 'site-rollback-001') == first


def test_site_key_is_independent_of_assessment_key(client, assessment_payload):
    headers = {'Idempotency-Key':'shared-key-0001'}
    site = client.post('/api/v1/sites', headers=headers, json={'name':'새 합성 현장'})
    assert site.status_code == 201
    response = client.post('/api/v1/assessments', headers=headers,
                           json={**assessment_payload, 'site_id':site.json()['site_id']})
    assert response.status_code == 201
