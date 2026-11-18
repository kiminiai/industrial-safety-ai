import copy

import pytest
from fastapi.testclient import TestClient

from app import tbm_schema
from app.access_backup import snapshot
from app.errors import DomainError
from app.integrations import DisabledSearch
from app.main import create_app
from app.migration import backup_snapshot
from app.tbm_approval_context import reconcile
from conftest import KEY
from test_access_api import access, auth
from test_workflow_requests import create, saved, transition
from scripts.check_end_to_end_workflow import verify_approval_context


def test_disabled_and_non_developer_cannot_read_approval_context(access):
    c, _, *_, tokens = access
    path = '/api/v1/admin/kpi/tbm/none/revisions/1/approval-context'
    params = {'request_id': 'none', 'approval_version': 1}
    assert c.get(path, params=params, headers=auth(tokens, 'developer')).status_code == 503
    for role in ('admin', 'worker'):
        assert c.get(path, params=params, headers=auth(tokens, role)).status_code == 403


def test_exact_historical_approval_and_mismatches_are_separate_from_current_and_effects(access, monkeypatch):
    old, store, *_, tokens = access
    requested = create(access, measurement_group='verification').json()
    source = saved(access)
    submitted = transition(access, requested, 'submit', who='worker',
                           assessment_id=source['assessment_id'], assessment_version=1).json()
    approved = transition(access, submitted, 'approve').json()
    db = old.app.state.repository.db
    tbm_schema.initialize(db)
    monkeypatch.setenv('TBM_PREPARATION_ENABLED', '1')
    app = create_app(database=db, api_key=KEY, access_store=store, enforce_user_auth=True,
                     search_provider=DisabledSearch())
    with TestClient(app, headers={'X-Project-Key': KEY, **auth(tokens, 'developer')}) as c:
        prep = c.post('/api/v1/tbm/preparations', json={
            'site_id': source['site_id'], 'title': 'private synthetic title',
            'work_date': '2026-11-18', 'work_text': 'private synthetic work',
            'assessment_reference': {'assessment_id': source['assessment_id'], 'version': 1}},
            headers={'Idempotency-Key': 'approval-context-prep-0001'}).json()
        path = f"/api/v1/admin/kpi/tbm/{prep['tbm_id']}/revisions/1/approval-context"
        params = {'request_id': approved['work_id'], 'approval_version': approved['version'],
                  'expected_request_version': approved['version']}
        business_before, account_before = backup_snapshot(db), snapshot(store)
        response = c.get(path, params=params)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['approved_snapshot_reference_verified'] and result['current_approved_reference_verified']
        assert result['measurement_group'] == 'verification'
        for name in ['approval_before_preparation_verified', 'human_reuse_verified',
                     'training_performed_verified', 'condition_coverage_scored']:
            assert result[name] is False
        assert result['kpi11_approved_reuse_percent'] is None
        live_check = verify_approval_context(c, {role: auth(tokens, role) for role in ('admin', 'worker', 'developer')},
                                             approved['work_id'], prep['tbm_id'], 1)
        assert live_check['context'] == result
        assert live_check['developer_status'] == 200 and live_check['admin_status'] == live_check['worker_status'] == 403
        assert response.headers['cache-control'] == 'no-store'
        assert 'private synthetic' not in response.text
        assert c.get(path, params={**params, 'approval_version': submitted['version']}).status_code == 422
        assert c.get(path, params={**params, 'request_id': 'missing'}).status_code == 404
        assert c.get(path, params={**params, 'expected_request_version': 999}).status_code == 409
        assert c.get(path.replace('/1/', '/999/'), params=params).status_code == 404
        for role in ('admin', 'worker'):
            assert c.get(path, params=params, headers=auth(tokens, role)).status_code == 403
        assert backup_snapshot(db) == business_before and snapshot(store) == account_before

        repo = app.state.repository
        for field, value in [('assessment_reference', None),
                             ('assessment_reference', {'assessment_id': source['assessment_id'], 'version': 999}),
                             ('site_id', 'another-site')]:
            changed = copy.deepcopy(prep); changed['input'][field] = value
            checked = reconcile(store, repo, changed, approved['work_id'], approved['version'])
            assert not checked['approved_snapshot_reference_verified']
        class MissingRevision:
            def revision(self, *args):
                raise DomainError('NOT_FOUND', 'missing', 404)
        assert not reconcile(store, MissingRevision(), prep, approved['work_id'], approved['version'])['approved_immutable_revision_exists']
        class BrokenStorage:
            def revision(self, *args):
                raise DomainError('STORAGE_UNAVAILABLE', 'unavailable', 503)
        with pytest.raises(DomainError) as exc:
            reconcile(store, BrokenStorage(), prep, approved['work_id'], approved['version'])
        assert exc.value.status == 503

        reopened = transition(access, approved, 'reopen', note='synthetic reopen').json()
        assert reopened['state'] != 'approved'
        result = c.get(path, params={k: v for k, v in params.items() if k != 'expected_request_version'}).json()
        assert result['approved_snapshot_reference_verified'] and not result['selected_approval_is_current']
        assert not result['current_approved_reference_verified']
        assert c.get(path, params=params).status_code == 409
        assert old.get('/api/v1/capabilities').json()['kpi_measurement']['tbm_approval_context_url_template'].endswith('/approval-context')
