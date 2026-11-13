"""Start an explicitly configured local development stack; never downloads or resets data."""
from pathlib import Path
import argparse,json,os,socket,subprocess,shutil,time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

def wait_for_service(name, probe, process=None, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f'{name} exited during startup; check its local runtime log.')
        try:
            if probe():
                return
        except (OSError, URLError, ValueError):
            pass
        time.sleep(.5)
    raise RuntimeError(f'{name} did not become ready; check its local runtime log.')

def ready_status(port, route, expected):
    with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{port}{route}',timeout=2) as response:
        body = json.loads(response.read(4096))
    return isinstance(body,dict) and body.get('status') == expected

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),1):return True
    except OSError:return False

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir',type=Path,required=True)
    args=parser.parse_args();runtime=args.runtime_dir.resolve()
    paths=json.loads((runtime/'runtime-paths.json').read_text(encoding='utf-8'))
    private=json.loads((runtime/'private-config.json').read_text(encoding='utf-8'))
    backend=Path(paths['backend_path']);frontend=Path(paths['frontend_path'])
    def spawn(command,cwd,name,env):
        with (runtime/(name+'.log')).open('ab') as log:
            process=subprocess.Popen([str(x) for x in command],cwd=cwd,env=env,stdout=log,stderr=log,
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        (runtime/(name+'.pid')).write_text(str(process.pid));print(name+' started')
        return process
    env={**os.environ,'PYTHONUTF8':'1','PYTHONPATH':'','MYSQL_HOST':'127.0.0.1','MYSQL_PORT':'3307',
         'MYSQL_DATABASE':'risk_dev','MYSQL_USER':'risk_backend','MYSQL_PASSWORD':private['mysql_password'],
         'BACKEND_API_KEY':private['api_key'],'SEARCH_BACKEND':paths.get('search_backend','bm25'),'BM25_MODE':'B',
         'ANALYSIS_REPO_PATH':paths['analysis_path'],'BM25_DATA_PATH':paths['corpus_path'],
         'BM25_SOURCE_SHA256':paths['source_sha256'],'LOCAL_LLM_BASE_URL':'http://127.0.0.1:8001/v1',
         'LOCAL_LLM_MODEL':'qwen-local-dev','LOCAL_MODEL_EGRESS_REVIEWED':'1',
         'MODEL_TIMEOUT_SECONDS':'180','MODEL_MAX_TOKENS':'600','ASSESSMENT_EXCEL_EXPORT_ENABLED':'1',
         'ASSESSMENT_CSV_EXPORT_ENABLED':'1','TBM_PREPARATION_ENABLED':'1','TBM_PPTX_EXPORT_ENABLED':'1',
         'CORS_ORIGINS':'http://127.0.0.1:5173,http://localhost:5173'}
    if env['SEARCH_BACKEND']=='e5':
        env.update(E5_MODEL_PATH=paths['e5_model_path'],E5_CACHE_PATH=paths['e5_cache_path'],
                   HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    if paths.get('access_enabled'):
        env.update(AUTH_API_ENABLED='1',AUTH_DATABASE_URL=private['auth_database_url'],
                   AUTH_ENFORCEMENT_ENABLED='1' if paths.get('access_enforced') else '0')
    if paths.get('team_identity_enabled'):
        env.update(TEAM_IDENTITY_ENABLED='1',TEAM_IDENTITY_SECRET=private['team_identity_secret'])
    if not listening(3307):
        mysql=runtime/'mysql/mysql-8.4.13-winx64'
        if not (runtime/'mysql-data/mysql').exists():raise RuntimeError('Initialize the private development database first.')
        process=spawn([mysql/'bin/mysqld.exe','--basedir='+str(mysql),'--datadir='+str(runtime/'mysql-data'),
                       '--bind-address=127.0.0.1','--port=3307','--mysqlx=0','--console'],runtime,'mysql',os.environ)
        wait_for_service('MySQL',lambda:listening(3307),process)
    if not listening(8001):
        model_env={**os.environ,'PYTHONPATH':'','LOCAL_MODEL_PATH':paths['model_path'],
                   'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','PYTHONUTF8':'1'}
        process=spawn([paths['model_python'],backend/'scripts/local_model_server.py'],backend,'model-python',model_env)
        wait_for_service('Qwen',lambda:ready_status(8001,'/health','ok'),process)
    api_process = None
    if not listening(8000):
        api_process=spawn([paths['backend_python'],'-m','uvicorn','app.main:create_app','--factory','--host','127.0.0.1',
                           '--port','8000','--no-access-log'],backend,'api',env)
    wait_for_service('API',lambda:ready_status(8000,'/ready','ready'),api_process)
    if not listening(5173):
        node=shutil.which('node')
        if not node:raise RuntimeError('Node must be installed before starting the UI.')
        frontend_env = {**os.environ, 'BACKEND_API_KEY': private['api_key'],
                        'BACKEND_URL': 'http://127.0.0.1:8000'}
        spawn([node,frontend/'node_modules/vite/bin/vite.js'],frontend,'frontend',frontend_env)
    team_config = runtime/'team-server.json'
    if team_config.is_file():
        team = json.loads(team_config.read_text(encoding='utf-8'))
        port = team.get('gateway_port',8040)
        if type(port) is not int or not 1024 <= port <= 65535 or port in (3307,8000,8001,5173):
            raise ValueError('Use a separate unprivileged gateway port.')
        node = shutil.which('node')
        if not node:raise RuntimeError('Node must be installed before building the team UI.')
        subprocess.run([node,str(frontend/'node_modules/vite/bin/vite.js'),'build'],cwd=frontend,check=True)
        if not listening(port):
            gateway=spawn([paths['backend_python'],'-m','scripts.team_gateway','--config',team_config],
                          backend,'team-gateway',{**os.environ,'PYTHONPATH':'','PYTHONUTF8':'1'})
            wait_for_service('team gateway',lambda:listening(port),gateway,timeout=30)
        print('Private team UI: '+team['public_origin'])
    print('UI: http://127.0.0.1:5173 / API: 8000 / model: 8001 / MySQL: 3307')
    print('API /ready confirmed. Check the team HTTPS origin separately.')

if __name__=='__main__':main()
