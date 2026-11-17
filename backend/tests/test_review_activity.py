import csv
import io

import pytest
from sqlalchemy import update

from app.access_backup import snapshot, validate, restore_empty
from app.access_store import AccessStore, users
from app.migration import backup_snapshot
from test_access_api import access, auth
from test_workflow_requests import create, saved, transition

PATH = '/api/v1/admin/review-observations'


def setup_review(access):
    c, store, *rest = access
    store.clock = lambda: 1000
    request = create(access, measurement_group='verification').json()
    source = saved(access)
    submitted = transition(access, request, 'submit', 'worker', assessment_id=source['assessment_id'], assessment_version=1).json()
    store.clock = lambda: 1100
    changed = transition(access, submitted, 'request_changes', note='synthetic correction').json()
    store.clock = lambda: 1200
    resubmitted = transition(access, changed, 'submit', 'worker', assessment_id=source['assessment_id'], assessment_version=1).json()
    store.clock = lambda: 1300
    approved = transition(access, resubmitted, 'approve').json()
    assert approved['state'] == 'approved'
    return changed, approved, source


def body(decision, start=1000000, **changes):
    return dict(request_id=decision['work_id'], decision_version=decision['version'],
        method='manual_observation', evidence_id='synthetic-observation', coverage_complete=True,
        segments=[dict(state=state, started_at_ms=start+a, ended_at_ms=start+b)
                  for state, a, b in [('active', 0, 10000), ('waiting', 10000, 30000),
                                      ('inactive', 30000, 40000), ('active', 40000, 45000)]], **changes)


def post(access, data, key='observe-review-0001', who='admin'):
    return access[0].post(PATH, json=data, headers={**auth(access[-1], who), 'Idempotency-Key': key})


def metrics(access, **params):
    r = access[0].get('/api/v1/admin/workflow/assessment-metrics',
        params={'measurement_group': 'verification', **params}, headers=auth(access[-1]))
    assert r.status_code == 200, r.text
    return next(x for x in r.json()['results'] if x['id'] == 8)


def test_repeated_rounds_missing_coverage_and_history_are_not_zero(access, tmp_path):
    c, store, *rest = access
    changed, approved, source = setup_review(access)
    before = backup_snapshot(c.app.state.repository.db)['hashes']
    assert metrics(access)['value'] is None and metrics(access)['denominator'] == 1
    first = post(access, body(changed)); assert first.status_code == 201, first.text
    observation = first.json()
    assert (observation['active_ms'], observation['waiting_ms'], observation['inactive_ms']) == (15000, 20000, 10000)
    assert observation['assessment_id'] == source['assessment_id'] and observation['assessment_version'] == 1
    assert metrics(access)['value'] is None  # Approval round still missing.
    second_body = body(approved, 1200000); second_body['coverage_complete'] = False
    second = post(access, second_body, 'observe-review-0002').json()
    assert metrics(access)['value'] is None
    store.clock = lambda: 1400
    correction = {**second_body, 'coverage_complete': True, 'expected_version': second['version']}
    r = c.put(PATH+'/'+second['work_id'], json=correction,
              headers={**auth(access[-1]), 'Idempotency-Key': 'correct-review-0001'})
    assert r.status_code == 200, r.text
    assert metrics(access)['value'] == 30  # Both review rounds, no wait/inactive.
    assert metrics(access, request_id=approved['work_id'])['value'] == 30
    assert metrics(access, request_id='missing')['denominator'] == 0
    assert metrics(access, measurement_group='field', request_id=approved['work_id'])['denominator'] == 0
    assert metrics(access, as_of=1350)['value'] is None
    listed = c.get(PATH, params={'request_id': approved['work_id'], 'as_of': 1350}, headers=auth(access[-1]))
    assert listed.json()['items'][1]['version'] == 1
    latest = c.get(PATH, params={'request_id': approved['work_id']}, headers=auth(access[-1]))
    assert latest.json()['items'][1]['version'] == 2 and latest.headers['cache-control'] == 'no-store'
    exported = c.get(PATH+'.csv', params={'request_id': approved['work_id']}, headers=auth(access[-1]))
    rows = list(csv.DictReader(io.StringIO(exported.text.lstrip('\ufeff'))))
    assert len(rows) == 2 and sum(int(x['active_ms']) for x in rows) == 30000
    assert backup_snapshot(c.app.state.repository.db)['hashes'] == before
    assert c.get('/api/v1/assessment-requests/'+approved['work_id'], headers=auth(access[-1])).json() == approved
    backup = snapshot(store); validate(backup)
    target = AccessStore('sqlite:///'+str(tmp_path/'restored.sqlite'), test=True)
    try:
        target.initialize()
        restore_empty(target, backup)
        assert snapshot(target)['tables']['service_work_items'] == backup['tables']['service_work_items']
        assert snapshot(target)['tables']['service_work_events'] == backup['tables']['service_work_events']
    finally:
        target.engine.dispose()


def test_retries_conflicts_wrong_decision_and_permissions(access):
    c, store, admin, worker, other, tokens = access
    changed, approved, _ = setup_review(access)
    data = body(changed)
    first = post(access, data).json()
    assert post(access, data).json() == first
    assert post(access, {**data, 'evidence_id': 'different'}).status_code == 409
    assert post(access, data, 'duplicate-round-0001').status_code == 409
    assert post(access, body(approved, 1200000), 'worker-create-0001', 'worker').status_code == 403
    for suffix in ('', '.csv'):
        assert c.get(PATH+suffix, params={'request_id': approved['work_id']}, headers=auth(tokens, 'worker')).status_code == 403
    assert post(access, {**data, 'decision_version': 2}, 'not-review-0001').status_code == 422
    assert post(access, {**data, 'decision_version': 999}, 'missing-review-0001').status_code == 422
    assert post(access, {**data, 'request_id': 'missing'}, 'missing-parent-0001').status_code == 404
    correction = {**data, 'expected_version': 1}
    headers = {**auth(tokens), 'Idempotency-Key': 'correction-once-0001'}
    assert c.put(PATH+'/'+first['work_id'], json=correction, headers=headers).status_code == 200
    assert c.put(PATH+'/'+first['work_id'], json=correction, headers=headers).json()['version'] == 2
    assert c.put(PATH+'/'+first['work_id'], json=correction,
                 headers={**auth(tokens), 'Idempotency-Key': 'stale-correct-0001'}).status_code == 409
    assert c.put(PATH+'/'+first['work_id'], json={**correction, 'expected_version': 2, 'decision_version': approved['version']},
                 headers={**auth(tokens), 'Idempotency-Key': 'relink-correct-0001'}).status_code == 422
    # A different administrator still cannot attribute observations to the reviewer.
    with store.transaction() as conn:
        conn.execute(update(users).where(users.c.user_id == other['user_id']).values(role='admin'))
    assert post(access, body(approved, 1200000), 'other-reviewer-0001', 'other').status_code == 403
    assert c.get(PATH, params={'request_id': approved['work_id'], 'as_of': 9999999999}, headers=auth(tokens)).status_code == 422


@pytest.mark.parametrize('mutation', ['overlap', 'gap', 'reverse', 'zero', 'before_submission', 'after_decision',
                                     'boolean', 'unknown_state', 'empty', 'unknown_field'])
def test_invalid_time_observations_are_rejected(access, mutation):
    changed, _, _ = setup_review(access)
    data = body(changed)
    if mutation == 'overlap': data['segments'][1]['started_at_ms'] -= 1
    elif mutation == 'gap': data['segments'][1]['started_at_ms'] += 1
    elif mutation == 'reverse': data['segments'].reverse()
    elif mutation == 'zero': data['segments'][0]['ended_at_ms'] = data['segments'][0]['started_at_ms']
    elif mutation == 'before_submission': data['segments'][0]['started_at_ms'] = 999999
    elif mutation == 'after_decision': data['segments'][-1]['ended_at_ms'] = 1101001
    elif mutation == 'boolean': data['segments'][0]['started_at_ms'] = True
    elif mutation == 'unknown_state': data['segments'][0]['state'] = 'inferred'
    elif mutation == 'empty': data['segments'] = []
    else: data['automatically_approved'] = True
    assert post(access, data).status_code == 422
    assert metrics(access)['value'] is None


def test_missing_round_after_reopen_cannot_reuse_old_complete_measurement(access):
    changed, approved, _ = setup_review(access)
    post(access, body(changed)); post(access, body(approved, 1200000), 'observe-second-0001')
    assert metrics(access)['value'] == 30
    access[1].clock = lambda: 1400
    reopened = transition(access, approved, 'reopen', note='synthetic further review').json()
    assert metrics(access)['denominator'] == 0
    submitted = transition(access, reopened, 'submit', 'worker', assessment_id=approved['assessment_id'], assessment_version=1).json()
    access[1].clock = lambda: 1500
    final = transition(access, submitted, 'approve').json()
    assert metrics(access)['value'] is None and metrics(access)['denominator'] == 1
    assert post(access, body(final, 1400000), 'observe-third-0001').status_code == 201
    assert metrics(access)['value'] == 45


def test_overlapping_activity_across_other_reviews_is_rejected(access):
    changed, approved, _ = setup_review(access)
    assert post(access, body(changed)).status_code == 201
    # Inject a second independent synthetic request at the same observation time.
    access[1].clock = lambda: 1000
    other = create(access, key='second-request-0001', measurement_group='verification').json()
    source = access[0].post('/api/v1/assessments', json={'site_id': access[0].request_site,
        'title': 'other synthetic', 'document_state': 'saved', 'tasks': [{'name': 'task', 'risk_items': [{'hazard': 'risk'}]}]},
        headers={**auth(access[-1], 'worker'), 'Idempotency-Key': 'other-document-0001'}).json()
    submitted = transition(access, other, 'submit', 'worker', key='submit-other-0001',
                           assessment_id=source['assessment_id'], assessment_version=1).json()
    access[1].clock = lambda: 1100
    reviewed = transition(access, submitted, 'approve', key='approve-other-0001').json()
    response = post(access, body(reviewed), 'overlap-review-0001')
    assert response.status_code == 409 and response.json()['error']['code'] == 'REVIEW_ACTIVITY_OVERLAP'
    assert metrics(access)['value'] is None
