"""A running port must not turn a stale API into a successful deployment."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from app import release
from scripts import start_local_stack, start_team_store, store


@pytest.fixture
def installation(tmp_path, monkeypatch):
    frontend = tmp_path / 'frontend'
    (frontend / 'dist').mkdir(parents=True)
    (frontend / 'dist' / 'index.html').write_text('unchanged test frontend')
    runtime = tmp_path / 'runtime'
    runtime.mkdir()
    backend = Path(start_team_store.__file__).resolve().parents[1]
    (runtime / 'runtime-paths.json').write_text(json.dumps({
        'frontend_path': str(frontend), 'backend_path': str(backend), 'search_backend': 'disabled'}))
    (runtime / 'team-server.json').write_text(json.dumps({
        'public_origin': 'https://device.example.ts.net', 'api_origin': 'http://127.0.0.1:8000',
        'frontend_dist': str(frontend / 'dist'), 'allowed_logins': ['test@example.invalid']}))
    cfg = SimpleNamespace(frontend=frontend, key='synthetic-team-key-' + 'x' * 32,
        ports={'mysql': 13306, 'llm': 18001, 'api': 8000, 'ui': 5196}, api_env={},
        url=lambda name: 'http://127.0.0.1:8000')
    monkeypatch.setattr(store, 'Settings', lambda path: cfg)
    monkeypatch.setattr(store, 'check_dependencies', lambda cfg: None)
    monkeypatch.setattr(release, 'checkout_commit', lambda path: 'a' * 40)
    monkeypatch.setattr(start_local_stack, 'listening', lambda port: True)
    monkeypatch.setattr(start_local_stack, 'ready_status', lambda *args: True)
    monkeypatch.setattr(start_local_stack, 'wait_for_service', lambda name, check, *args, **kw: check())
    monkeypatch.setattr(start_team_store.subprocess, 'Popen', lambda *a, **kw: pytest.fail('Must not replace running processes'))
    monkeypatch.setattr(start_team_store.subprocess, 'run', lambda *a, **kw: pytest.fail('Must not rebuild frontend'))
    return runtime, frontend


@pytest.mark.parametrize('reported', ['a' * 40, 'b' * 40, None])
def test_existing_api_must_match_clean_backend_before_start_succeeds(installation, monkeypatch, reported, capsys):
    runtime, frontend = installation
    requests = []
    def respond(request):
        requests.append(request.url.path)
        if request.url.path == '/api/v1/capabilities':
            return httpx.Response(200, json={'backend_commit': reported, 'storage': 'mysql', 'search_connected': False})
        return httpx.Response(403, json={'error': {'code': 'TEAM_ACCESS_DENIED'}},
                              headers={'X-Team-Request-ID': 'synthetic-trace'})
    client = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: client(**kw, transport=httpx.MockTransport(respond)))
    if reported == 'a' * 40:
        start_team_store.start(runtime)
        assert 'Team gateway ready' in capsys.readouterr().out
        assert requests == ['/api/v1/capabilities', '/ready']
    else:
        with pytest.raises(RuntimeError, match='another backend version'):
            start_team_store.start(runtime)
        assert not capsys.readouterr().out
        assert requests == ['/api/v1/capabilities']
    assert (frontend / 'dist' / 'index.html').read_text() == 'unchanged test frontend'
    assert not list(runtime.glob('*.pid'))


def test_uncommitted_backend_is_rejected_before_launch_or_network(installation, monkeypatch):
    runtime, _ = installation
    monkeypatch.setattr(release, 'checkout_commit', lambda path: None)
    monkeypatch.setattr(httpx, 'Client', lambda **kw: pytest.fail('Must reject local source before network access'))
    with pytest.raises(RuntimeError, match='Commit the reviewed backend'):
        start_team_store.start(runtime)


def test_python_model_restart_preserves_offline_boundary_and_waits_for_health(tmp_path):
    python = tmp_path / 'python.exe'
    python.write_bytes(b'test placeholder')
    model = tmp_path / 'model'
    model.mkdir()
    backend = Path(start_team_store.__file__).resolve().parents[1]
    launched, waited = [], []
    child = object()
    def launch(*args):
        launched.append(args)
        return child
    def wait(name, check, process):
        assert process is child
        waited.append((name, check()))
    start_team_store.start_python_model(SimpleNamespace(ports={'llm': 8001}),
        {'model_python': str(python), 'model_path': str(model)}, backend,
        launch, wait, lambda port, route, status: (port, route, status))
    assert len(launched) == 1
    name, command, directory, env = launched[0]
    assert name == 'model-python' and directory == backend
    assert command == [str(python.resolve()), str(backend / 'scripts/local_model_server.py')]
    assert env['LOCAL_MODEL_PATH'] == str(model.resolve())
    assert env['HF_HUB_OFFLINE'] == env['TRANSFORMERS_OFFLINE'] == '1'
    assert env['PYTHONPATH'] == ''
    assert waited == [('Python local model', (8001, '/health', 'ok'))]


@pytest.mark.parametrize('port', [8001, 8002])
def test_missing_or_incompatible_python_model_does_not_spawn(tmp_path, port):
    with pytest.raises(ValueError):
        start_team_store.start_python_model(SimpleNamespace(ports={'llm': port}), {},
            tmp_path, lambda *args: pytest.fail('Must not launch unconfigured model'),
            lambda *args: pytest.fail('Must not wait for missing model'), lambda *args: False)
