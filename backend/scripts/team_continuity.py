import argparse,json,os,socket,subprocess,time
from pathlib import Path
import httpx

def healthy(port,path):
    try:
        with httpx.Client(trust_env=False,timeout=5) as c:
            r=c.get(f'http://127.0.0.1:{port}{path}')
            return r.status_code==200 and (r.json().get('status')=='ready' if port in (8042,8044,8046,8050,8051,8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087) else r.json().get('database')=='mysql')
    except (httpx.HTTPError,ValueError):return False

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1):return True
    except OSError:return False

def launch(config,name,args,cwd):
    environment={**os.environ,'PYTHONUTF8':'1'}
    if name=='team-tbm-fixed' and config.get('accident_cases_csv'):
        source=Path(config['accident_cases_csv'])
        if not source.is_absolute() or not source.is_file():raise ValueError('Local accident CSV required')
        environment['TBM_ACCIDENT_CASES_CSV']=str(source)
    if config.get('accident_cases_csv') and name=='team-tbm-fixed':
        environment['TBM_ACCIDENT_CASES_CSV']=config['accident_cases_csv']
    if config.get('private_runtime') and name=='team-tbm-fixed':
        from scripts.start_team_store import private_trace_env
        paths=json.loads((Path(config['private_runtime'])/'runtime-paths.json').read_text(encoding='utf-8-sig'))
        environment.update(private_trace_env(paths))
        environment['SAFEMATE_LANGSMITH_RECEIPT_FILE']=str(Path(config['output'])/'tbm-trace-receipts.jsonl')
    with (Path(config['output'])/(name+'.log')).open('ab') as log:
        return subprocess.Popen([config['python'],'-X','utf8',*args],cwd=cwd,
            env=environment,stdout=log,stderr=log,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

def router_arguments(config):
    args=['-m','scripts.team_continuity','--router']
    if config.get('router_port') in (8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087) and config.get('tbm_port') in (8057,8072,8084,8086):
        gateway_port={8055:8056,8059:8058,8061:8060,8065:8064,8067:8066,8069:8068,8071:8070,8073:8070,8081:8080,8083:8082,8085:8082,8087:8088}[config['router_port']]
        args+=['--api-target','http://127.0.0.1:'+str(gateway_port),'--tbm-target','http://127.0.0.1:'+str(config['tbm_port']),'--port',str(config['router_port'])]
    elif config.get('router_port',8042)==8046:
        args+=['--api-target','http://127.0.0.1:8045','--tbm-target','http://127.0.0.1:8047','--port','8046']
    elif config.get('router_port')==8044 and config.get('tbm_port')==8048:
        args+=['--api-target','http://127.0.0.1:8043','--tbm-target','http://127.0.0.1:8048','--port','8044']
    elif config.get('router_port') in (8050,8051) and config.get('tbm_port')==8049:
        args+=['--api-target','http://127.0.0.1:8043','--tbm-target','http://127.0.0.1:8049','--port',str(config['router_port'])]
    if config.get('frontend_from_api') is True:
        args.append('--frontend-from-api')
    return args

def recover_legacy_tbm(config,state):
    """Restore only an explicitly configured legacy worker, never replace one."""
    legacy=config.get('legacy_tbm')
    if legacy is None:return
    if (config.get('tbm_port',8041),config.get('router_port',8042)) not in ((8047,8046),(8048,8044),(8049,8050),(8049,8051),(8057,8055),(8057,8059),(8057,8061),(8057,8065),(8057,8067),(8057,8069),(8057,8071),(8072,8073),(8072,8081),(8072,8083),(8084,8085),(8086,8087)):
        raise ValueError('Legacy recovery requires reviewed 8047/8046 topology')
    required=('backend','tbm','team_config','private_config','model_key_file')
    if not isinstance(legacy,dict) or any(not isinstance(legacy.get(key),str) or not legacy[key].strip() for key in required):
        raise ValueError('Explicit legacy worker paths required')
    name='team-tbm-legacy'
    if listening(8041) or (name in state and state[name].poll() is None):return
    if not healthy(8040,'/tbm/api/status'):return
    args=[str(Path(legacy['tbm'])/'run-integrated.py'),'--backend',legacy['backend'],
        '--team-config',legacy['team_config'],'--private-config',legacy['private_config'],
        '--model-key-file',legacy['model_key_file'],'--port','8041']
    state[name]=launch(config,name,args,legacy['backend'])

def gateway_port_for_router(router_port):
    return {8055:8056,8059:8058,8061:8060,8065:8064,8067:8066,8069:8068,8071:8070,8073:8070,8081:8080,8083:8082,8085:8082,8087:8088}.get(router_port,8043 if router_port in (8044,8050,8051) else 8045)


def supervise(config):
    state={}
    tbm_port=config.get('tbm_port',8041);router_port=config.get('router_port',8042)
    if (tbm_port,router_port) not in ((8041,8042),(8047,8046),(8048,8044),(8049,8050),(8049,8051),(8057,8055),(8057,8059),(8057,8061),(8057,8065),(8057,8067),(8057,8069),(8057,8071),(8072,8073),(8072,8081),(8072,8083),(8084,8085),(8086,8087)):
        raise ValueError('Reviewed continuity topology only')
    while True:
        try:
            recover_legacy_tbm(config,state)
            gateway_port=gateway_port_for_router(router_port)
            if config.get('gateway_config') and not listening(gateway_port):
                state['traced-gateway']=launch(config,'traced-gateway',['-m','scripts.team_gateway','--config',config['gateway_config']],config['backend'])
            router_args=router_arguments(config)
            for port,name,args,cwd,path in [
                (tbm_port,'team-tbm-fixed',[str(Path(config['tbm'])/'run-integrated.py'),'--backend',config['backend'],
                    '--team-config',config['team_config'],'--private-config',config['private_config'],
                    '--model-key-file',config['model_key_file'],'--port',str(tbm_port)],config['backend'],'/tbm/api/status'),
                (router_port,'team-continuity-router',router_args,config['router_backend'],'/team-continuity-health')]:
                if not healthy(port,path) and not listening(port) and (name not in state or state[name].poll() is not None):
                    if port==tbm_port and not healthy(8040,'/tbm/api/status'):continue
                    state[name]=launch(config,name,args,cwd)
            ready=healthy(router_port,'/team-continuity-health')
            if ready and not state.get('served'):
                result=subprocess.run([config['tailscale'],'serve','--bg','--https=443',f'http://127.0.0.1:{router_port}'],capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
                state['served']=result.returncode==0
            status='serving' if ready and state.get('served') else 'preparing'
        except Exception:status='recovery_error'
        dest=Path(config['output'])/'team-continuity-status.json';pending=dest.with_suffix('.tmp');pending.write_text(json.dumps({'status':status,'checked_at':time.time(),'api_restarted':False,'model_restarted':False}),encoding='utf-8');pending.replace(dest)
        time.sleep(5)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--router',action='store_true');parser.add_argument('--config',type=Path)
    parser.add_argument('--api-target',choices=['http://127.0.0.1:8040','http://127.0.0.1:8043','http://127.0.0.1:8045','http://127.0.0.1:8056','http://127.0.0.1:8058','http://127.0.0.1:8060','http://127.0.0.1:8064','http://127.0.0.1:8066','http://127.0.0.1:8068','http://127.0.0.1:8070','http://127.0.0.1:8080','http://127.0.0.1:8082','http://127.0.0.1:8088'],default='http://127.0.0.1:8040')
    parser.add_argument('--frontend-from-api',action='store_true',help='Serve HTML/assets and service-release from the same reviewed API gateway')
    parser.add_argument('--tbm-target',choices=['http://127.0.0.1:8047','http://127.0.0.1:8048','http://127.0.0.1:8049','http://127.0.0.1:8057','http://127.0.0.1:8072','http://127.0.0.1:8084','http://127.0.0.1:8086'])
    parser.add_argument('--port',type=int,choices=[8042,8044,8046,8050,8051,8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087],default=8042);a=parser.parse_args()
    if a.router:
        import uvicorn
        from app.team_continuity import create_router
        uvicorn.run(create_router(api_target=a.api_target,port=a.port,tbm_target=a.tbm_target,frontend_from_api=a.frontend_from_api),host='127.0.0.1',port=a.port,proxy_headers=False,access_log=False)
    elif a.config:supervise(json.loads(a.config.read_text(encoding='utf-8-sig')))
    else:parser.error('--router or --config required')

if __name__=='__main__':main()
