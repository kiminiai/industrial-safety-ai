"""Start the private team gateway on a host with an existing store MySQL and local model."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import traceback


def validate_installation_paths(backend,frontend,paths,team,api_origin):
    """Shared by startup and the read-only pre-deployment check."""
    if frontend != Path(paths['frontend_path']).resolve() or backend != Path(paths['backend_path']).resolve():
        raise ValueError('The configured backend or frontend does not match this installation.')
    if team['api_origin'] != api_origin or Path(team['frontend_dist']).resolve() != frontend/'dist':
        raise ValueError('The gateway does not point at this installation.')


def start(runtime, *, rebuild=False):
    import httpx
    from app.release import checkout_commit
    from app.team_gateway import GatewaySettings
    from scripts.start_local_stack import listening, ready_status, wait_for_service
    from scripts.store import Settings

    runtime = runtime.resolve(strict=True)
    paths = json.loads((runtime/'runtime-paths.json').read_text(encoding='utf-8-sig'))
    team_path = runtime/'team-server.json'
    team = json.loads(team_path.read_text(encoding='utf-8-sig'))
    cfg = Settings(runtime/'store.json')
    backend = Path(__file__).resolve().parents[1]
    expected_commit = checkout_commit(backend)
    if not expected_commit:
        raise RuntimeError('Commit the reviewed backend changes before starting the team server.')
    gateway_port = team.get('gateway_port', 8040)
    validate_installation_paths(backend,cfg.frontend,paths,team,cfg.url('api'))
    if type(gateway_port) is not int or gateway_port in cfg.ports.values() or not 1024 <= gateway_port <= 65535:
        raise ValueError('A separate gateway port is required.')
    env = {**os.environ, **cfg.api_env}
    env.update(private_trace_env(paths))
    env.update(reviewed_reference_env(paths))
    env['WORKER_SERVICE_ACCESS_ENABLED'] = '1' if paths.get('worker_service_access_enabled') else '0'
    env['TBM_LLM_EDUCATION_ENABLED'] = '1' if paths.get('tbm_llm_education_enabled') else '0'
    env['TBM_LLM_MODEL'] = paths.get('tbm_llm_model', '')
    env['TBM_INPUT_MODEL'] = paths.get('tbm_input_model', '')
    env['TBM_MEDIA_CATALOG_PATH'] = paths.get('tbm_media_catalog_path', '')
    env['PUBLIC_MEDIA_RECEIPT_PATH'] = paths.get('public_media_receipt_path', '')
    env['WORK_INPUT_ASSISTANT_ENABLED'] = '1' if paths.get('work_input_assistant_enabled') else '0'
    env['WORK_INPUT_MODEL'] = paths.get('work_input_model', '')
    env['PASSWORD_LOGIN_ENABLED']='1' if paths.get('password_login_enabled') else '0'
    env['PASSWORD_LOGIN_REQUIRED']='1' if paths.get('password_login_required') else '0'
    if paths.get('access_enabled'):
        private=json.loads((runtime/'private-config.json').read_text(encoding='utf-8-sig'))
        env.update(AUTH_API_ENABLED='1',AUTH_DATABASE_URL=private['auth_database_url'],
                   AUTH_ENFORCEMENT_ENABLED='1' if paths.get('access_enforced') else '0')
    if paths.get('team_identity_enabled'):
        private=json.loads((runtime/'private-config.json').read_text(encoding='utf-8-sig'))
        env.update(TEAM_IDENTITY_ENABLED='1',TEAM_IDENTITY_SECRET=private['team_identity_secret'])
    search = paths['search_backend']
    if search == 'disabled':
        env['SEARCH_BACKEND'] = 'disabled'
    elif search != 'e5' or not cfg.corpus.is_file():
        raise ValueError('The E5 deployment needs its matching indexed source file.')

    def launch(name, command, directory, environment):
        with (runtime/(name+'.log')).open('ab') as log:
            process = subprocess.Popen(command, cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=log, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (runtime/(name+'.pid')).write_text(str(process.pid), encoding='ascii')
        return process

    if not listening(cfg.ports['mysql']):
        db = launch('mysql', mysql_start_command(paths), runtime, os.environ)
        wait_for_service('MySQL', lambda: listening(cfg.ports['mysql']), db)
    if not listening(cfg.ports['llm']) and cfg.llm_backend == 'ollama' and paths.get('ollama_executable'):
        model_env = {**os.environ, 'OLLAMA_HOST':cfg.url('llm'), 'OLLAMA_MODELS':paths['ollama_models']}
        model = launch('ollama', [paths['ollama_executable'],'serve'], runtime, model_env)
        wait_for_service('Ollama', lambda: listening(cfg.ports['llm']), model)
    if not listening(cfg.ports['llm']) and cfg.llm_backend == 'openai':
        start_python_model(cfg, paths, backend, launch, wait_for_service, ready_status)
    wait_for_service('Store DB and model', lambda: dependencies_ready(cfg))

    if rebuild or not (cfg.frontend/'dist/index.html').is_file():
        if listening(gateway_port):
            raise RuntimeError('Stop the managed team gateway before rebuilding its assets.')
        subprocess.run([shutil.which('node') or 'node', str(cfg.frontend/'node_modules/vite/bin/vite.js'), 'build'],
                       cwd=cfg.frontend, check=True, timeout=180)
    GatewaySettings(team['public_origin'], team['api_origin'], cfg.key, team['allowed_logins'], Path(team['frontend_dist']))
    api = None
    if not listening(cfg.ports['api']):
        api = launch('api', [paths['backend_python'], '-m','uvicorn','app.main:create_app','--factory',
                            '--host','127.0.0.1','--port',str(cfg.ports['api']),'--no-access-log'], backend, env)
    wait_for_service('API', lambda: ready_status(cfg.ports['api'],'/ready','ready'), api)
    with httpx.Client(trust_env=False, timeout=10) as client:
        result = client.get(cfg.url('api')+'/api/v1/capabilities', headers={'X-Project-Key':cfg.key})
        result.raise_for_status()
        caps = result.json()
        if caps.get('backend_commit') != expected_commit:
            raise RuntimeError('The API is running another backend version. Restart the managed API before continuing.')
        reported = (caps.get('search') or {}).get('engine') if caps.get('search_connected') else 'disabled'
        if caps.get('storage') != 'mysql' or reported != search:
            raise RuntimeError('The API on this port does not match the configured storage/search mode.')
    # Main API recovery is independent of optional TBM configuration. Never
    # leave it stopped merely because the auxiliary checkout needs review.
    tbm=None
    if paths.get('tbm_integration') is not None:
        from scripts.tbm_startup import reviewed_config,ensure_model
        if gateway_port!=8040:raise ValueError('The optional TBM integration uses gateway port 8040')
        tbm=reviewed_config(paths['tbm_integration'],backend)
        ensure_model(tbm,backend,launch,listening,wait_for_service)
    if not listening(gateway_port):
        command=[paths['backend_python'],'-m','scripts.team_gateway','--config',str(team_path)]
        if tbm is not None:
            from scripts.tbm_startup import gateway_command
            command=gateway_command(tbm,paths,runtime)
        gateway = launch('team-gateway', command,
                         backend, {**os.environ,'PYTHONPATH':'','PYTHONUTF8':'1'})
        wait_for_service('team gateway', lambda: listening(gateway_port), gateway, timeout=30)
    # Serve supplies the verified identity. A direct unauthenticated local
    # request must reach this gateway and receive its normal access denial.
    with httpx.Client(trust_env=False, timeout=8) as client:
        response = client.get(f'http://127.0.0.1:{gateway_port}/ready')
        if (response.status_code != 403 or not response.headers.get('X-Team-Request-ID')
                or response.json().get('error', {}).get('code') != 'TEAM_ACCESS_DENIED'):
            raise RuntimeError('The configured gateway port did not return the expected private gateway response.')
    if tbm is not None:
        from scripts.tbm_startup import check_gateway
        check_gateway(tbm)
    print('Team gateway ready on loopback. Verify the actual team HTTPS origin.')


def private_trace_env(paths):
    """Explicit opt-in; only API workers receive the private key-file reference."""
    values = {'SAFEMATE_LANGSMITH_ENABLED': '0', 'LANGSMITH_API_KEY': '',
              'SAFEMATE_LANGSMITH_KEY_FILE': '', 'SAFEMATE_LANGSMITH_RECEIPT_FILE': '',
              'LANGSMITH_TRACING': 'false', 'LANGCHAIN_TRACING_V2': 'false'}
    if paths.get('private_langsmith_enabled') is True:
        key = Path(paths.get('private_langsmith_key_file', ''))
        if not key.is_absolute() or not key.is_file() or key.stat().st_size > 1024:
            raise ValueError('Configure an existing private LangSmith key file.')
        values.update(SAFEMATE_LANGSMITH_ENABLED='1', SAFEMATE_LANGSMITH_KEY_FILE=str(key),
                      LANGSMITH_ENDPOINT='https://api.smith.langchain.com')
        if paths.get('private_langsmith_receipt_file'):
            receipt = Path(paths['private_langsmith_receipt_file'])
            if not receipt.is_absolute() or not receipt.parent.is_dir():
                raise ValueError('Configure an absolute existing private receipt directory.')
            values['SAFEMATE_LANGSMITH_RECEIPT_FILE'] = str(receipt)
    return values


def mysql_start_command(paths):
    """Resume an explicitly installed DB; never guess a data directory or initialize one."""
    executable = paths.get('mysql_executable')
    defaults = paths.get('mysql_defaults_file')
    if not isinstance(executable, str) or not executable or not isinstance(defaults, str) or not defaults:
        raise RuntimeError('MySQL is stopped. Configure mysql_executable and mysql_defaults_file '
                           'for the existing database; no database is initialized automatically.')
    if not Path(executable).is_file() or not Path(defaults).is_file():
        raise RuntimeError('The configured MySQL executable or defaults file is missing. '
                           'Restore the existing installation; do not initialize a replacement database.')
    return [executable, '--defaults-file='+defaults,
            '--bind-address=127.0.0.1', '--mysqlx=0', '--console']


def start_python_model(cfg, paths, backend, launch, wait, ready):
    """Resume the explicitly configured offline Python model after a reboot."""
    if cfg.ports['llm'] != 8001:
        raise ValueError('The Python development model binds loopback port 8001.')
    engine=paths.get('model_engine','transformers')
    if engine not in ('transformers','llama_cpp'):raise ValueError('Unknown configured model engine')
    if engine=='llama_cpp':
        import hashlib
        import re
        import httpx
        executable=Path(paths.get('llama_executable',''))
        weights=Path(paths.get('llama_model_path',''))
        expected=paths.get('llama_model_sha256','')
        threads=paths.get('llama_threads',6)
        port=paths.get('llama_port',8062)
        if (not executable.is_file() or not weights.is_file() or not re.fullmatch('[0-9a-f]{64}',expected)
                or type(threads) is not int or not 1<=threads<=20 or type(port) is not int
                or not 1024<=port<=65535 or port in (*cfg.ports.values(),8040,8051,8054)):
            raise ValueError('Configure explicit verified quantized model paths, threads and a separate loopback port')
        with weights.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest()!=expected:raise ValueError('Quantized model hash mismatch')
        if not listening_model(port):
            raw=launch('model-llama',[str(executable),'--model',str(weights),'--host','127.0.0.1','--port',str(port),
                '--alias',cfg.model,'--ctx-size','8192','--threads',str(threads),'--parallel','1','--jinja'],backend,os.environ)
            wait('Quantized model',lambda:ready(port,'/health','ok'),raw)
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=10) as client:
            response=client.get(f'http://127.0.0.1:{port}/v1/models');response.raise_for_status()
            if cfg.model not in {row['id'] for row in response.json()['data']}:raise ValueError('Quantized model alias mismatch')
    python = Path(paths.get('backend_python' if engine=='llama_cpp' else 'model_python', ''))
    model_path = Path(paths.get('model_path', ''))
    script = backend / 'scripts/local_model_server.py'
    if not python.is_file() or not script.is_file() or not model_path.is_dir():
        raise ValueError('Configure the installed model Python and local model directory.')
    environment = {**os.environ, 'PYTHONPATH': '', 'PYTHONUTF8': '1',
                   'LOCAL_MODEL_PATH': str(model_path.resolve()),
                   'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'}
    environment.update(LOCAL_MODEL_ENGINE=engine,LOCAL_MODEL_ALIAS=cfg.model,LOCAL_MODEL_PORT='8001')
    if engine=='llama_cpp':environment['LOCAL_MODEL_QUANTIZED_BASE_URL']=f'http://127.0.0.1:{port}/v1'
    model = launch('model-python', [str(python.resolve()), str(script)], backend, environment)
    wait('Python local model', lambda: ready(8001, '/health', 'ok'), model)


def reviewed_reference_env(paths):
    """Persist only the three explicit local reviewed-reference file paths."""
    mapping={'reviewed_kosha_candidates':'SAFEMATE_KOSHA_CANDIDATES',
             'reviewed_kosha_source_csv':'SAFEMATE_KOSHA_SOURCE_CSV',
             'reviewed_kosha_reviews':'SAFEMATE_KOSHA_REVIEWS'}
    if not any(paths.get(key) for key in mapping):return {}
    result={}
    for key,variable in mapping.items():
        path=Path(paths.get(key,''))
        if not path.is_absolute() or not path.is_file():
            raise ValueError('Explicit existing local reviewed-reference files required')
        result[variable]=str(path)
    return result


def listening_model(port):
    from scripts.start_local_stack import listening
    return listening(port)


def dependencies_ready(cfg):
    import httpx
    from scripts.store import check_dependencies
    from sqlalchemy.exc import OperationalError
    try:
        check_dependencies(cfg)
    except (httpx.TransportError, OperationalError):
        return False
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', required=True, type=Path)
    parser.add_argument('--rebuild', action='store_true', help='Build the approved UI before a deployment.')
    parser.add_argument('--log', action='store_true', help='Write unattended startup results to the private runtime folder.')
    args = parser.parse_args()
    if args.log:
        with (args.runtime_dir/'startup.log').open('a', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
            print(datetime.now().astimezone().isoformat(), 'SafeMate startup', flush=True)
            try:
                start(args.runtime_dir, rebuild=args.rebuild)
            except Exception:
                traceback.print_exc(file=log)
                raise SystemExit(1)
    else:
        start(args.runtime_dir, rebuild=args.rebuild)
