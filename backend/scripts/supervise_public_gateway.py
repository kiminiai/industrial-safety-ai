"""Keep a stable public gateway; application releases never stop old workers."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import httpx
from app.public_gateway import read_registry

def healthy(url,path='/health'):
    try:
        with httpx.Client(trust_env=False,timeout=4,headers={'Host':'desktop-dvrjegp.tailf0cb1c.ts.net:10000'}) as client:
            response=client.get(url+path)
            return response.status_code==200
    except httpx.HTTPError:return False

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1):return True
    except OSError:return False

def launch(config,args,cwd,name):
    with (Path(config['output'])/(name+'.log')).open('ab') as log:
        return subprocess.Popen([config['python'],'-X','utf8',*args],cwd=cwd,
            env={**os.environ,'PYTHONUTF8':'1'},stdin=subprocess.DEVNULL,stdout=log,stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW)

def step(config,state):
    registry=read_registry(config['registry'])
    gateway_port=config.get('gateway_port',8099)
    if gateway_port not in (8099,8100):raise ValueError('Invalid gateway port')
    for name,release in registry['releases'].items():
        if healthy(release['url']):continue
        port=int(release['url'].rsplit(':',1)[1])
        child=state.get(name)
        if listening(port) or child is not None and child.poll() is None:continue
        args=['-m','scripts.start_public_demo','--root',release['storage'],'--origin',registry['origin'],
            '--tbm-checkout',release['tbm'],'--tbm-key-file',config['tbm_key_file'],'--frontend-dir',release['frontend']]
        if port!=8090:args+=['--port',str(port)]
        state[name]=launch(config,args,release['backend'],name)
    if not healthy(f'http://127.0.0.1:{gateway_port}','/gateway-health'):
        child=state.get('gateway')
        if not listening(gateway_port) and (child is None or child.poll() is not None):
            state['gateway']=launch(config,['-m','scripts.start_public_gateway','--registry',config['registry'],'--port',str(gateway_port)],config['backend'],'gateway')
        return 'starting'
    if not state.get('public_enabled'):
        result=subprocess.run([config['tailscale'],'funnel','--bg','--https=10000',f'http://127.0.0.1:{gateway_port}'],
            capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
        state['public_enabled']=result.returncode==0
    return 'serving' if state.get('public_enabled') else 'waiting_public_proxy'

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,required=True);args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding='utf-8-sig'));state={}
    while True:
        try:status=step(config,state)
        except Exception:status='recovery_error'
        dest=Path(config['output'])/'gateway-supervisor-status.json'
        pending=dest.with_suffix('.tmp');pending.write_text(json.dumps({'status':status,'checked_at':time.time(),'main_server_modified':False}),encoding='utf-8');pending.replace(dest)
        time.sleep(5)

if __name__=='__main__':main()
