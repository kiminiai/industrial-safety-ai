import pytest
from test_access_api import access, auth, draft

@pytest.fixture(autouse=True)
def enabled_exports(monkeypatch):
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED','1')

def test_enabled_workers_keep_login_roles_and_get_service_access_except_measurement(access,monkeypatch):
    monkeypatch.setenv('WORKER_SERVICE_ACCESS_ENABLED','1')
    client,store,*_,tokens=access
    document=draft(client,tokens,state='saved')
    for who in ('worker','other'):
        h=auth(tokens,who)
        assert client.get('/api/v1/auth/me',headers=h).json()['role']=='worker'
        permissions=client.get('/api/v1/workspace',headers=h).json()['permissions']
        assert permissions['assessment_export'] and permissions['manage_users'] and permissions['send_reminders']
        assert not permissions['measurement_tools'] and not permissions['telemetry_export']
        assert client.get('/api/v1/admin/users',headers=h).status_code==200
        assert client.get('/api/v1/admin/overview',headers=h).status_code==200
        for extension in ('xlsx','csv'):
            r=client.get('/api/v1/assessments/'+document['assessment_id']+'/export.'+extension,
                         params={'expected_version':document['version']},headers=h)
            assert r.status_code==200 and len(r.content)>100
        assert client.post('/api/v1/admin/kpi/calculate',json={},headers=h).status_code==403
        assert client.get('/api/v1/admin/telemetry/events',headers=h).status_code==403
        assert client.get('/api/v1/field-observations/export.csv',headers=h).status_code==403
    assert client.get('/api/v1/workspace',headers=auth(tokens,'developer')).json()['permissions']['measurement_tools']


def test_worker_service_expansion_is_explicit_and_does_not_change_default_policy(access,monkeypatch):
    monkeypatch.delenv('WORKER_SERVICE_ACCESS_ENABLED',raising=False)
    client,*_,tokens=access
    assert client.get('/api/v1/admin/users',headers=auth(tokens,'worker')).status_code==403
    assert not client.get('/api/v1/workspace',headers=auth(tokens,'worker')).json()['permissions']['assessment_export']


def test_worker_service_access_never_bypasses_workflow_self_review_checks(monkeypatch):
    from app.workflow_api import require_admin
    from app.errors import DomainError
    monkeypatch.setenv('WORKER_SERVICE_ACCESS_ENABLED','1')
    require_admin({'role':'worker'})
    with pytest.raises(DomainError):require_admin({'role':'developer'})
