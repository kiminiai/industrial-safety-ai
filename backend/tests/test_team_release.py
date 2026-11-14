import httpx
import pytest
import subprocess
from types import SimpleNamespace

from app.release import checkout_commit
from scripts.check_team_release import compare
from scripts import check_team_release
from app.team_gateway import frontend_build_id
from scripts.start_local_stack import wait_for_service


def assets(folder):
    (folder/'assets').mkdir()
    (folder/'index.html').write_bytes(b'<script type="module" src="/assets/app.js"></script>')
    (folder/'assets/app.js').write_bytes(b'example application')
    return {'/':(folder/'index.html').read_bytes(), '/assets/app.js':b'example application'}


@pytest.mark.parametrize('fault', ['none','old-api','missing-sha','missing-feature','stale-js','html-instead-of-js'])
def test_checks_the_api_process_and_the_bytes_actually_served(tmp_path, fault):
    files = assets(tmp_path)
    expected = 'a'*40
    def respond(req):
        assert req.method == 'GET' and 'x-project-key' not in req.headers
        if req.url.path == '/api/v1/capabilities':
            commit = {'old-api':'b'*40, 'missing-sha':None}.get(fault, expected)
            return httpx.Response(200,json={'backend_commit':commit,'tbm_preparation':{'request_adaptation':fault!='missing-feature'}})
        body = files[req.url.path]
        if req.url.path == '/assets/app.js' and fault in ('stale-js','html-instead-of-js'):
            body = files['/'] if fault == 'html-instead-of-js' else b'outdated JS'
        return httpx.Response(200,content=body)
    with httpx.Client(base_url='https://team.example.ts.net',transport=httpx.MockTransport(respond)) as client:
        report = compare(client, expected, tmp_path)
    assert report['ready'] == (fault == 'none')
    assert not report['database_writes_requested']
    assert not report['browser_workflow_tested']


def test_release_identity_does_not_label_changed_code_as_a_commit(tmp_path):
    def git(*args):
        return subprocess.check_output(['git','-C',str(tmp_path),*args],text=True).strip()
    git('init','-q')
    file = tmp_path/'source.txt'
    file.write_text('approved',encoding='utf-8')
    git('add','source.txt')
    git('-c','user.name=Test','-c','user.email=synthetic@example.invalid','commit','-qm','sample')
    assert checkout_commit(tmp_path) == git('rev-parse','HEAD')
    file.write_text('different',encoding='utf-8')
    assert checkout_commit(tmp_path) is None


def test_launcher_waits_for_readiness_and_reports_early_exit(monkeypatch):
    monkeypatch.setattr('scripts.start_local_stack.time.sleep',lambda _:None)
    observations = iter([False, True])
    wait_for_service('API',lambda:next(observations),SimpleNamespace(poll=lambda:None))
    with pytest.raises(RuntimeError,match='exited'):
        wait_for_service('API',lambda:True,SimpleNamespace(poll=lambda:1))


@pytest.mark.parametrize('fault', ['none', 'old-gateway', 'gateway-stale-ui', 'served-stale-ui', 'files-changed'])
def test_backend_only_verification_keeps_the_original_frontend(tmp_path, monkeypatch, capsys, fault):
    files = assets(tmp_path)
    fingerprint = frontend_build_id(tmp_path)
    commit = 'a' * 40
    calls = []
    def respond(request):
        calls.append(request.url.path)
        assert request.method == 'GET' and 'x-project-key' not in request.headers
        if request.url.path == '/api/v1/capabilities':
            return httpx.Response(200, json={'backend_commit': commit, 'tbm_preparation': {'request_adaptation': True}})
        if request.url.path == '/service-release':
            if fault == 'files-changed':
                (tmp_path / 'assets/app.js').write_bytes(b'concurrent modification')
            return httpx.Response(200, json={
                'ready': True, 'gateway_commit': 'b' * 40 if fault == 'old-gateway' else commit,
                'running_backend_commit': commit, 'frontend_matches_startup': True,
                'frontend_build_id': '0' * 64 if fault == 'gateway-stale-ui' else fingerprint})
        body = b'stale' if fault == 'served-stale-ui' and request.url.path.endswith('.js') else files[request.url.path]
        return httpx.Response(200, content=body)
    original = httpx.Client
    monkeypatch.setattr(check_team_release.httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(respond)))
    monkeypatch.setattr(check_team_release, 'diagnose', lambda url: {'ready': True})
    monkeypatch.setattr(check_team_release, 'checkout_commit', lambda folder: commit)
    monkeypatch.setattr(check_team_release.subprocess, 'run', lambda *a, **kw: pytest.fail('Must not build or change any checkout'))
    status = check_team_release.main(['--url', 'https://team.example.ts.net', '--served-dist', str(tmp_path),
                                      '--expected-build', fingerprint])
    import json
    report = json.loads(capsys.readouterr().out)
    assert status == (0 if fault == 'none' else 2)
    assert report['ready'] is (fault == 'none')
    assert report['frontend_reference'] == 'existing_served_assets'
    assert report['expected_frontend_build'] == fingerprint
    assert not report['frontend_source_commit_inferred']
    if fault != 'files-changed':
        assert frontend_build_id(tmp_path) == fingerprint
    assert set(calls) == {'/api/v1/capabilities', '/', '/assets/app.js', '/service-release'}


def test_backend_only_inspection_refuses_a_changed_baseline_before_network(tmp_path):
    assets(tmp_path)
    with pytest.raises(ValueError, match='changed before'):
        check_team_release.compare_existing(None, 'a' * 40, tmp_path, 'f' * 64)
