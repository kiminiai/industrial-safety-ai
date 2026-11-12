import httpx
import pytest
import subprocess
from types import SimpleNamespace

from app.release import checkout_commit
from scripts.check_team_release import compare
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
