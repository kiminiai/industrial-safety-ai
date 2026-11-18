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


def test_stopped_mysql_without_explicit_installation_fails_before_wait_or_other_startup(installation, monkeypatch):
    runtime, _ = installation
    monkeypatch.setattr(start_local_stack, 'listening', lambda port: port != 13306)
    monkeypatch.setattr(start_local_stack, 'wait_for_service', lambda *a, **kw: pytest.fail('Do not wait for a DB that was never started'))
    with pytest.raises(RuntimeError, match='MySQL is stopped.*mysql_executable'):
        start_team_store.start(runtime)
    assert not list(runtime.glob('*.pid'))


@pytest.mark.parametrize('fault', ['none', 'missing_executable', 'missing_defaults', 'empty', 'wrong_type'])
def test_mysql_start_command_only_resumes_explicit_existing_installation(tmp_path, fault):
    executable = tmp_path/'mysqld.exe'
    defaults = tmp_path/'existing.ini'
    executable.write_bytes(b'synthetic executable; never invoked')
    defaults.write_text('[mysqld]\nport=13306\n', encoding='utf-8')
    paths = {'mysql_executable': str(executable), 'mysql_defaults_file': str(defaults)}
    if fault == 'missing_executable': executable.unlink()
    if fault == 'missing_defaults': defaults.unlink()
    if fault == 'empty': paths['mysql_defaults_file'] = ''
    if fault == 'wrong_type': paths['mysql_executable'] = None
    before = defaults.read_bytes() if defaults.exists() else None
    if fault != 'none':
        with pytest.raises(RuntimeError): start_team_store.mysql_start_command(paths)
    else:
        command = start_team_store.mysql_start_command(paths)
        assert command == [str(executable), '--defaults-file='+str(defaults),
                           '--bind-address=127.0.0.1', '--mysqlx=0', '--console']
        assert not any('initialize' in option or 'datadir' in option for option in command)
    assert (defaults.read_bytes() if defaults.exists() else None) == before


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
    start_team_store.start_python_model(SimpleNamespace(ports={'llm': 8001},model='qwen-local-dev'),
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


@pytest.mark.parametrize('fault',['none','hash','tbm_port','alias'])
def test_quantized_restart_verifies_weights_and_does_not_take_tbm_port(tmp_path,monkeypatch,fault):
    import hashlib
    exe=tmp_path/'llama.exe';exe.write_bytes(b'placeholder-not-executed')
    weights=tmp_path/'model.gguf';weights.write_bytes(b'synthetic-test-weights')
    python=tmp_path/'python.exe';python.write_bytes(b'placeholder-not-executed')
    model_dir=tmp_path/'tokenizer';model_dir.mkdir()
    cfg=SimpleNamespace(ports={'llm':8001,'mysql':3307,'api':8000,'ui':5173},model='synthetic-fast')
    paths={'model_engine':'llama_cpp','llama_executable':str(exe),'llama_model_path':str(weights),
           'llama_model_sha256':'0'*64 if fault=='hash' else hashlib.sha256(weights.read_bytes()).hexdigest(),
           'llama_port':8054 if fault=='tbm_port' else 8062,'backend_python':str(python),'model_path':str(model_dir)}
    launched=[];waited=[]
    monkeypatch.setattr(start_team_store,'listening_model',lambda port:False)
    original=httpx.Client
    def respond(request):return httpx.Response(200,json={'data':[{'id':'wrong' if fault=='alias' else cfg.model}]})
    monkeypatch.setattr(start_team_store.httpx if hasattr(start_team_store,'httpx') else httpx,'Client',lambda **kw:original(**kw,transport=httpx.MockTransport(respond)))
    backend=Path(start_team_store.__file__).resolve().parents[1]
    def launch(*args):launched.append(args);return object()
    def wait(name,probe,child):waited.append(name);assert probe()
    if fault!='none':
        with pytest.raises(ValueError):start_team_store.start_python_model(cfg,paths,backend,launch,wait,lambda *a:True)
        assert not any(row[0]=='model-python' for row in launched)
    else:
        start_team_store.start_python_model(cfg,paths,backend,launch,wait,lambda *a:True)
        assert [row[0] for row in launched]==['model-llama','model-python']
        assert '--host' in launched[0][1] and '127.0.0.1' in launched[0][1]
        env=launched[1][3]
        assert env['LOCAL_MODEL_PORT']=='8001' and env['LOCAL_MODEL_QUANTIZED_BASE_URL']=='http://127.0.0.1:8062/v1'
        assert env['LOCAL_MODEL_ALIAS']==cfg.model and env['LOCAL_MODEL_ENGINE']=='llama_cpp'


@pytest.mark.parametrize('port', [8001, 8002])
def test_missing_or_incompatible_python_model_does_not_spawn(tmp_path, port):
    with pytest.raises(ValueError):
        start_team_store.start_python_model(SimpleNamespace(ports={'llm': port}), {},
            tmp_path, lambda *args: pytest.fail('Must not launch unconfigured model'),
            lambda *args: pytest.fail('Must not wait for missing model'), lambda *args: False)
