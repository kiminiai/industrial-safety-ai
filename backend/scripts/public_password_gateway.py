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
    if config.get('tbm_origin','http://127.0.0.1:8057') not in ('http://127.0.0.1:8057','http://127.0.0.1:8072','http://127.0.0.1:8084','http://127.0.0.1:8086'):
        raise ValueError('Reviewed TBM worker required')
    guests=None
    if config.get('automatic_guest_access'):
        from app.access_store import AccessStore
        from app.public_guest_sessions import GuestSessions,account_factory
        auth=json.loads(Path(config['auth_private_config']).read_text(encoding='utf-8-sig'))
        store=AccessStore(auth['auth_database_url'])
        store.check_ready()
        guests=GuestSessions(Path(config['output'])/'guest-sessions.sqlite',account_factory(store))
    app=create_public_gateway(api_origin=gateway['api_origin'],project_key=private['api_key'],
        frontend=gateway['frontend_dist'],tbm_origin=config.get('tbm_origin','http://127.0.0.1:8057'),
        legacy_tbm_origin=config.get('legacy_tbm_origin'),guest_sessions=guests)
    port=config.get('gateway_port',8101)
    if port not in (8101,8102,8103,8104,8105,8106,8107,8108,8110,8111,8112,8113): raise ValueError('Reviewed public QR port required')
    uvicorn.run(app,host='127.0.0.1',port=port,proxy_headers=False,access_log=False)

if __name__=='__main__':main()
