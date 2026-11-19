import argparse,json,os,socket,subprocess,time
from pathlib import Path
import httpx

def healthy(port,path):
    try:
        with httpx.Client(trust_env=False,timeout=5) as c:
            r=c.get(f'http://127.0.0.1:{port}{path}')
            return r.status_code==200 and (r.json().get('status')=='ready' if port==8042 else r.json().get('database')=='mysql')
    except (httpx.HTTPError,ValueError):return False

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1):return True
    except OSError:return False

def launch(config,name,args,cwd):
    with (Path(config['output'])/(name+'.log')).open('ab') as log:
        return subprocess.Popen([config['python'],'-X','utf8',*args],cwd=cwd,
            env={**os.environ,'PYTHONUTF8':'1'},stdout=log,stderr=log,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

def supervise(config):
    state={}
    while True:
        try:
            for port,name,args,cwd,path in [
                (8041,'team-tbm-fixed',[str(Path(config['tbm'])/'run-integrated.py'),'--backend',config['backend'],
                    '--team-config',config['team_config'],'--private-config',config['private_config'],
                    '--model-key-file',config['model_key_file'],'--port','8041'],config['backend'],'/tbm/api/status'),
                (8042,'team-continuity-router',['-m','scripts.team_continuity','--router'],config['router_backend'],'/team-continuity-health')]:
                if not healthy(port,path) and not listening(port) and (name not in state or state[name].poll() is not None):
                    if port==8041 and not healthy(8040,'/tbm/api/status'):continue
                    state[name]=launch(config,name,args,cwd)
            ready=healthy(8042,'/team-continuity-health')
            if ready and not state.get('served'):
                result=subprocess.run([config['tailscale'],'serve','--bg','--https=443','http://127.0.0.1:8042'],capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
                state['served']=result.returncode==0
            status='serving' if ready and state.get('served') else 'preparing'
        except Exception:status='recovery_error'
        dest=Path(config['output'])/'team-continuity-status.json';pending=dest.with_suffix('.tmp');pending.write_text(json.dumps({'status':status,'checked_at':time.time(),'api_restarted':False,'model_restarted':False}),encoding='utf-8');pending.replace(dest)
        time.sleep(5)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--router',action='store_true');parser.add_argument('--config',type=Path)
    parser.add_argument('--api-target',choices=['http://127.0.0.1:8040','http://127.0.0.1:8043'],default='http://127.0.0.1:8040')
    parser.add_argument('--port',type=int,choices=[8042,8044],default=8042);a=parser.parse_args()
    if a.router:
        import uvicorn
        from app.team_continuity import create_router
        uvicorn.run(create_router(api_target=a.api_target,port=a.port),host='127.0.0.1',port=a.port,proxy_headers=False,access_log=False)
    elif a.config:supervise(json.loads(a.config.read_text(encoding='utf-8-sig')))
    else:parser.error('--router or --config required')

if __name__=='__main__':main()
