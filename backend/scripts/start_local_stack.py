"""Start an explicitly configured local development stack; never downloads or resets data."""
from pathlib import Path
import argparse,json,os,socket,subprocess,shutil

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
        log=(runtime/(name+'.log')).open('ab')
        process=subprocess.Popen([str(x) for x in command],cwd=cwd,env=env,stdout=log,stderr=log,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        (runtime/(name+'.pid')).write_text(str(process.pid));print(name+' started')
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
    if not listening(3307):
        mysql=runtime/'mysql/mysql-8.4.13-winx64'
        if not (runtime/'mysql-data/mysql').exists():raise RuntimeError('Initialize the private development database first.')
        spawn([mysql/'bin/mysqld.exe','--basedir='+str(mysql),'--datadir='+str(runtime/'mysql-data'),
               '--bind-address=127.0.0.1','--port=3307','--mysqlx=0','--console'],runtime,'mysql',os.environ)
    if not listening(8001):
        model_env={**os.environ,'PYTHONPATH':'','LOCAL_MODEL_PATH':paths['model_path'],
                   'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','PYTHONUTF8':'1'}
        spawn([paths['model_python'],backend/'scripts/local_model_server.py'],backend,'model-python',model_env)
    if not listening(8000):
        spawn([paths['backend_python'],'-m','uvicorn','app.main:create_app','--factory','--host','127.0.0.1',
               '--port','8000','--no-access-log'],backend,'api',env)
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
            spawn([paths['backend_python'],'-m','scripts.team_gateway','--config',team_config],
                  backend,'team-gateway',{**os.environ,'PYTHONPATH':'','PYTHONUTF8':'1'})
        print('Private team UI: '+team['public_origin'])
    print('UI: http://127.0.0.1:5173 / API: 8000 / model: 8001 / MySQL: 3307')
    print('Start requested; check /ready and model /health before generating drafts.')

if __name__=='__main__':main()
