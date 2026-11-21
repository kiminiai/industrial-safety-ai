"""Supervised public QR entry. Reads secrets locally; never logs payloads or keys."""
import argparse
import json
from pathlib import Path
import uvicorn
from app.public_password_gateway import create_public_gateway

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True,type=Path)
    args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding='utf-8-sig'))
    gateway=json.loads(Path(config['gateway_config']).read_text(encoding='utf-8-sig'))
    private=json.loads((Path(config['gateway_config']).parent/'private-config.json').read_text(encoding='utf-8-sig'))
    app=create_public_gateway(api_origin=gateway['api_origin'],project_key=private['api_key'],
        frontend=gateway['frontend_dist'],tbm_origin='http://127.0.0.1:8057')
    port=config.get('gateway_port',8101)
    if port not in (8101,8102): raise ValueError('Reviewed public QR port required')
    uvicorn.run(app,host='127.0.0.1',port=port,proxy_headers=False,access_log=False)

if __name__=='__main__':main()
