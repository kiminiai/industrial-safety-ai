import io
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.public_demo import create_demo
from test_integrations import FakeLocalModel

ORIGIN = 'https://demo.example'


def fake_tbm(folder):
    api = FastAPI()
    @api.get('/api/status')
    def status():
        return {'token': 'private-tbm-token'}
    return api


@pytest.fixture
def demo(tmp_path, monkeypatch):
    for key in ('TEAM_IDENTITY_ENABLED', 'TBM_PREPARATION_ENABLED', 'AUTH_API_ENABLED', 'PASSWORD_LOGIN_REQUIRED'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED', '1')
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED', '1')
    app = create_demo(root=tmp_path, origin=ORIGIN, tbm_factory=fake_tbm, draft_provider=FakeLocalModel())
    with TestClient(app, base_url=ORIGIN, headers={'Origin': ORIGIN}) as client:
        yield client


def enter(client):
    result = client.post('/demo/session', json={})
    assert result.status_code == 200
    assert 'HttpOnly' in result.headers['set-cookie'] and 'Secure' in result.headers['set-cookie']
    return {'X-Demo-Token': result.json()['csrf'], 'Idempotency-Key': 'synthetic-demo-123'}


def save(client, headers):
    site = client.post('/api/v1/sites', json={'name': '체험 현장'}, headers=headers).json()
    result = client.post('/api/v1/assessments', headers=headers, json={
        'site_id': site['site_id'], 'title': '체험 평가표', 'document_state': 'saved',
        'tasks': [{'name': '체험 작업', 'risk_items': [{'hazard': '합성 위험', 'measures': [{'text': '검토할 대책'}]}]}]})
    assert result.status_code == 201
    return result.json()


def test_anonymous_entry_no_login_and_sample_search_save_download(demo):
    assert demo.get('/').status_code == 200
    assert demo.get('/health').json()['login_required'] is False
    assert demo.get('/health',headers={'Host':'127.0.0.1:8093'}).status_code == 200
    headers = enter(demo)
    search = demo.get('/api/v1/search', params={'q': '지게차 화물 운반', 'limit': 5})
    assert search.status_code == 200 and search.json()['items']
    saved = save(demo, headers)
    exported = demo.get('/api/v1/assessments/' + saved['assessment_id'] + '/export.xlsx', params={'expected_version': 1})
    assert exported.status_code == 200 and zipfile.is_zipfile(io.BytesIO(exported.content))


def test_visitors_cannot_read_other_visitor_documents(demo):
    first = enter(demo)
    saved = save(demo, first)
    demo.cookies.clear()
    enter(demo)
    assert demo.get('/api/v1/assessments/' + saved['assessment_id']).status_code == 404
    assert demo.get('/api/v1/assessments').json()['total'] == 0


def test_unknown_work_has_no_fabricated_search_results(demo):
    enter(demo)
    result = demo.get('/api/v1/search', params={'q': '검증되지않은작업XYZ', 'limit': 5})
    assert result.status_code == 200 and result.json()['items'] == []


def test_latest_guided_ui_candidate_contract_stays_in_guest_storage(demo):
    headers=enter(demo)
    result=demo.post('/api/v1/search/risk-candidates',json={'query':'지게차 화물 운반'},headers=headers)
    assert result.status_code==200
    body=result.json()
    assert body['contract_version']=='risk-candidates-v1' and body['items']
    assert 'DEMO-' in str(body)
    assert demo.get('/api/v1/admin/users').status_code==404


def test_production_identity_environment_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv('AUTH_API_ENABLED', '1')
    with pytest.raises(ValueError, match='isolated demo launcher'):
        create_demo(root=tmp_path, origin=ORIGIN)


@pytest.mark.parametrize('path', ['/api/v1/admin/users', '/api/v1/auth/login',
    '/api/v1/telemetry/events', '/docs', '/service-release'])
def test_management_and_internal_routes_not_public(demo, path):
    enter(demo)
    assert demo.get(path).status_code == 404


def test_csrf_host_and_session_checks(demo):
    assert demo.get('/api/v1/sites').status_code == 401
    assert demo.post('/demo/session', headers={'Origin': 'https://evil.example'}, json={}).status_code == 403
    headers = enter(demo)
    assert demo.post('/api/v1/sites', json={'name': 'x'}).status_code == 403
    assert demo.get('/health', headers={'Host': 'evil.example'}).status_code == 403
    assert demo.post('/api/v1/sites', headers=headers, json={'name': '합성'}).status_code == 201


def test_existing_ui_bootstrap_and_token_redaction(demo):
    assert demo.get('/api/v1/capabilities').status_code == 401
    assert demo.get('/api/v1/notifications').status_code == 401
    headers = enter(demo)
    assert demo.get('/ready').json()['status'] == 'ready'
    assert demo.get('/api/v1/capabilities').json()['model_connected'] is True
    assert demo.get('/api/v1/notifications').json()['items'] == []
    status = demo.get('/tbm/api/status')
    assert status.status_code == 200
    assert status.json()['token'] == headers['X-Demo-Token']
    assert 'private-tbm-token' not in status.text


def test_site_edit_and_json_errors_match_existing_frontend(demo):
    headers = enter(demo)
    site = demo.post('/api/v1/sites', json={'name':'체험 현장'}, headers=headers).json()
    payload = {'name':'변경한 체험 현장','location':None,'expected_name':site['name'],'expected_location':site['location']}
    changed = demo.put('/api/v1/sites/'+site['site_id'], json=payload, headers=headers)
    assert changed.status_code == 200 and changed.json()['name'] == payload['name']
    bad = demo.post('/api/v1/sites', json={'name':'x'})
    assert bad.status_code == 403 and bad.json()['error']['code'] == 'DEMO_HTTP_403'
    assert bad.headers['X-Request-ID']
    demo.cookies.clear()
    enter(demo)
    assert demo.put('/api/v1/sites/'+site['site_id'], json=payload, headers=enter(demo)).status_code == 404


def test_original_spa_assets_and_deep_links(tmp_path, monkeypatch):
    for key in ('TEAM_IDENTITY_ENABLED', 'TBM_PREPARATION_ENABLED', 'AUTH_API_ENABLED'):
        monkeypatch.delenv(key, raising=False)
    ui = tmp_path/'dist'
    (ui/'assets').mkdir(parents=True)
    (ui/'index.html').write_text('<title>SafeMate</title><div id="root"></div>')
    (ui/'assets'/'index-abc.js').write_text('console.log("existing React app")')
    app = create_demo(root=tmp_path/'data', origin=ORIGIN, frontend_dir=ui)
    with TestClient(app, base_url=ORIGIN) as client:
        for route in ('/', '/homepage', '/assessment/new', '/tbm', '/tbm-management', '/assessments'):
            assert client.get(route).text == (ui/'index.html').read_text()
        assert client.get('/assets/index-abc.js').status_code == 200
        compressed = client.get('/assets/index-abc.js', headers={'Accept-Encoding':'gzip'})
        assert compressed.headers['content-encoding'] == 'gzip'
        assert compressed.text == 'console.log("existing React app")'
        assert 'immutable' in compressed.headers['cache-control']
        assert 'no-store' in client.get('/').headers['cache-control']
        for route in ('/private-config.json','/api/not-public','/assets/../index.html'):
            assert client.get(route).status_code == 404


def test_prewarmed_guest_is_claimed_once_with_fresh_expiry(tmp_path, monkeypatch):
    for key in ('TEAM_IDENTITY_ENABLED', 'TBM_PREPARATION_ENABLED', 'AUTH_API_ENABLED'):
        monkeypatch.delenv(key, raising=False)
    clock = [100]
    calls = []
    def factory(folder):
        calls.append(folder)
        return fake_tbm(folder)
    app = create_demo(root=tmp_path, origin=ORIGIN, tbm_factory=factory, clock=lambda:clock[0], prewarm=True)
    with TestClient(app, base_url=ORIGIN, headers={'Origin':ORIGIN}) as client:
        assert len(calls) == 1 and len(app.state.sessions) == 0
        clock[0] += 20000
        headers = enter(client)
        assert len(calls) == 1
        assert client.get('/api/v1/sites').status_code == 200
        first = save(client, headers)
        client.cookies.clear()
        enter(client)
        assert len(calls) == 2
        assert client.get('/api/v1/assessments/'+first['assessment_id']).status_code == 404


def test_capacity_and_expiry_are_enforced(tmp_path):
    clock = [100]
    app = create_demo(root=tmp_path, origin=ORIGIN, tbm_factory=fake_tbm, clock=lambda: clock[0], max_sessions=1)
    with TestClient(app, base_url=ORIGIN, headers={'Origin': ORIGIN}) as client:
        enter(client)
        clock[0] += 4*3600
        assert client.get('/api/v1/sites').status_code == 401
        client.cookies.clear()
        assert client.post('/demo/session', json={}).status_code == 429
