"""Recover the authenticated public QR transport without restarting application workers."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import httpx

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True,type=Path)
    args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding='utf-8-sig'))
    out=Path(config['output']);out.mkdir(parents=True,exist_ok=True)
    child=None
    connected=False
    port=config.get('gateway_port',8101)
    if port not in (8101,8102,8103,8104,8105,8106,8107,8108,8110,8111,8112,8113): raise ValueError('Reviewed public QR port required')
    while True:
        try:
            with socket.socket() as sock:
                listening=sock.connect_ex(('127.0.0.1',port))==0
            if not listening and (child is None or child.poll() is not None):
                with (out/'gateway.log').open('ab') as log:
                    child=subprocess.Popen([config['python'],'-X','utf8','-m','scripts.public_password_gateway','--config',str(args.config.resolve())],
                        cwd=config['backend'],env={**os.environ,'PYTHONUTF8':'1'},stdin=subprocess.DEVNULL,
                        stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
            with httpx.Client(trust_env=False,timeout=5) as client:
                ready=client.get(f'http://127.0.0.1:{port}/gateway-health',headers={'Host':'desktop-dvrjegp.tailf0cb1c.ts.net:10000'}).status_code==200
            if ready and not connected:
                result=subprocess.run([config['tailscale'],'funnel','--bg','--https=10000',f'http://127.0.0.1:{port}'],capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
                connected=result.returncode==0
            status={'status':'serving' if ready and connected else 'preparing','checked_at':time.time(),
                    'public_mode':'automatic-session-real-service' if config.get('automatic_guest_access') else 'password-authenticated-real-service','ui_modified':False}
        except Exception:
            status={'status':'recovery_pending','checked_at':time.time()}
        (out/'status.json').write_text(json.dumps(status),encoding='utf-8')
        time.sleep(5)

if __name__=='__main__':main()
