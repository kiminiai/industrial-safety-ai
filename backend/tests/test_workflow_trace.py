import csv
import io
import json

from fastapi.testclient import TestClient
from sqlalchemy import update

from app import tbm_schema
from app.access_backup import snapshot
from app.access_store import work_items
from app.errors import DomainError
from app.integrations import DisabledSearch
from app.main import create_app
from app.migration import backup_snapshot
from app.workflow_trace import reconcile
from conftest import KEY
from test_access_api import access, auth
from test_action_workflow import change
from test_workflow_requests import create, saved, transition


def trace(access, request, **params):
    return access[0].get('/api/v1/admin/assessment-requests/'+request['work_id']+'/trace',
                         params=params, headers=auth(access[-1]))


def test_incomplete_request_is_not_false_success_and_roles_are_enforced(access):
    request = create(access, measurement_group='verification').json()
    response = trace(access, request)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    report = response.json()
    assert not report['structural_trace_complete'] and report['invalid_link_count'] == 0
    assert report['records'][0]['stage'] == 'requested' and 'submitted' in report['missing_stages']
    assert trace(access, request, expected_version=2).status_code == 409
    for suffix in ('', '.csv'):
        path = '/api/v1/admin/assessment-requests/'+request['work_id']+'/trace'+suffix
        assert access[0].get(path, headers=auth(access[-1], 'worker')).status_code == 403
    assert access[0].get('/api/v1/admin/assessment-requests/missing/trace', headers=auth(access[-1])).status_code == 404


def setup_source(access):
    request = create(access, measurement_group='verification').json()
    document = saved(access)
    submitted = transition(access, request, 'submit', 'worker', assessment_id=document['assessment_id'], assessment_version=1).json()
    approved = transition(access, submitted, 'approve').json()
    assert approved['state'] == 'approved'
    return approved, document


def test_complete_document_links_csv_and_reopen_preserve_historical_truth(access, monkeypatch):
    old, store, admin, worker, other, tokens = access
    approved, source = setup_source(access)
    db = old.app.state.repository.db; tbm_schema.initialize(db)
    monkeypatch.setenv('TBM_PREPARATION_ENABLED', '1')
    app = create_app(database=db, api_key=KEY, access_store=store, enforce_user_auth=True,
                     search_provider=DisabledSearch())
    with TestClient(app, headers={'X-Project-Key': KEY, **auth(tokens)}) as c:
        prep = c.post('/api/v1/tbm/preparations', json={'site_id': source['site_id'], 'title': 'synthetic',
            'work_date': '2026-11-18', 'work_text': 'synthetic work',
            'assessment_reference': {'assessment_id': source['assessment_id'], 'version': 1}},
            headers={'Idempotency-Key': 'trace-preparation-0001'}).json()
        delivery = c.post('/api/v1/tbm-deliveries', json={'approved_request_id': approved['work_id'],
            'tbm_id': prep['tbm_id'], 'tbm_version': 1, 'started_at': 100, 'ended_at': 200,
            'participant_refs': ['synthetic-person'], 'education_content': 'synthetic report',
            'action_notes': 'synthetic followup', 'evidence_refs': ['synthetic-evidence']},
            headers={**auth(tokens, 'worker'), 'Idempotency-Key': 'trace-delivery-0001'})
        assert delivery.status_code == 201, delivery.text
        action = c.post('/api/v1/corrective-actions', json={'approved_request_id': approved['work_id'],
            'title': 'synthetic action', 'instructions': 'synthetic instruction',
            'assignee_user_id': worker['user_id'], 'due_at': 100}, headers={'Idempotency-Key': 'trace-action-0001'}).json()
        reported = change(access, action, 'report', 'worker', note='synthetic report', evidence_refs=['synthetic-proof']).json()
        confirmed = change(access, reported, 'confirm', note='synthetic final check').json()
        assert confirmed['state'] == 'confirmed'
        report = c.post('/api/v1/assessment-reports', json={'title': 'synthetic report',
            'approved_request_ids': [approved['work_id']]}, headers={'Idempotency-Key': 'trace-report-0001'})
        assert report.status_code == 201, report.text
        business_before, access_before = backup_snapshot(db), snapshot(store)
        result = trace(access, approved).json()
        assert result['structural_trace_complete'] and result['invalid_link_count'] == 0
        assert result['current_approved_trace_complete']
        assert set(result['required_stages']) <= {r['stage'] for r in result['records']}
        assert not result['real_world_execution_verified'] and not result['automatic_kpi_packet_written']
        linked = [r for r in result['records'] if r['approved_request_version'] is not None]
        assert all(r['matches_linked_approval'] and r['matches_current_submission'] for r in linked)
        exported = c.get('/api/v1/admin/assessment-requests/'+approved['work_id']+'/trace.csv')
        rows = list(csv.DictReader(io.StringIO(exported.text.lstrip('\ufeff'))))
        assert len(rows) == len(result['records']) and all(r['link_valid'] == 'True' for r in rows)
        assert backup_snapshot(db) == business_before and snapshot(store) == access_before
        assert all('synthetic instruction' not in json.dumps(r) for r in result['records'])
        reopened = transition(access, approved, 'reopen', note='synthetic new review').json()
        result = trace(access, reopened).json()
        assert not result['current_approval_active']
        assert not result['current_approved_trace_complete']
        assert result['structural_trace_complete']  # Existing historical links still exist.
        assert all(r['matches_linked_approval'] for r in result['records'] if r['approved_request_version'] is not None)
        resubmitted = transition(access, reopened, 'submit', 'worker', assessment_id=source['assessment_id'], assessment_version=1).json()
        reapproved = transition(access, resubmitted, 'approve').json()
        result = trace(access, reapproved).json()
        assert result['structural_trace_complete']  # Earlier approval remains complete.
        assert not result['current_approved_trace_complete']  # Never borrow earlier delivery/actions.
        assert result['complete_approval_versions'] == [approved['version']]
        assert 'delivery_reported' in result['missing_stages']


def test_missing_source_is_reported_but_database_errors_are_not_hidden(access, monkeypatch):
    approved, _ = setup_source(access)
    repo = access[0].app.state.repository
    def missing(*args): raise DomainError('NOT_FOUND', 'synthetic missing', 404)
    monkeypatch.setattr(repo, 'revision', missing)
    result = trace(access, approved).json()
    assert result['invalid_link_count'] == 2 and not result['structural_trace_complete']
    assert 'approved' in result['missing_stages']
    def unavailable(*args): raise DomainError('STORE_UNAVAILABLE', 'synthetic outage', 503)
    monkeypatch.setattr(repo, 'revision', unavailable)
    assert trace(access, approved).status_code == 503


def test_wrong_linked_approval_is_not_counted_as_matching(access):
    c, store, admin, worker, other, tokens = access
    approved, _ = setup_source(access)
    action = c.post('/api/v1/corrective-actions', json={'approved_request_id': approved['work_id'],
        'title': 'synthetic action', 'instructions': 'synthetic', 'assignee_user_id': worker['user_id'], 'due_at': 100},
        headers={**auth(tokens), 'Idempotency-Key': 'invalid-link-action-0001'}).json()
    # Simulate a bad imported link only in the disposable test DB.
    action['approved_request_version'] = 999
    with store.transaction() as conn:
        conn.execute(update(work_items).where(work_items.c.kind == 'corrective_action',
            work_items.c.work_id == action['work_id']).values(payload_json=json.dumps(action)))
    result = trace(access, approved).json()
    assert result['invalid_link_count'] == 1
    invalid = next(r for r in result['records'] if r['stage'] == 'action_assigned')
    assert invalid['matches_linked_approval'] is False and not invalid['link_valid']
