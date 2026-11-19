"""Launch only the isolated public demo; never changes existing team services."""
import argparse
import os
from pathlib import Path
import sys

import httpx
import uvicorn

from app.providers import LocalChatProvider
from app.public_demo import create_demo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--origin', required=True)
    p.add_argument('--tbm-checkout', type=Path, required=True)
    p.add_argument('--tbm-key-file', type=Path, required=True)
    p.add_argument('--frontend-dir', type=Path)
    p.add_argument('--port',type=int,choices=range(8090,8099),default=8090)
    args = p.parse_args()
    tbm = args.tbm_checkout.resolve(strict=True)
    if not (tbm/'backend/tbm_reference_mvp/service.py').is_file() or not args.tbm_key_file.is_file():
        raise ValueError('Reviewed TBM checkout and local model key required')
    sys.path.insert(0, str(tbm/'backend'))
    os.environ.update(ASSESSMENT_EXCEL_EXPORT_ENABLED='1', ASSESSMENT_CSV_EXPORT_ENABLED='1',
        TBM_PREPARATION_ENABLED='0', AUTH_API_ENABLED='0', AUTH_ENFORCEMENT_ENABLED='0',
        PASSWORD_LOGIN_ENABLED='0', PASSWORD_LOGIN_REQUIRED='0', TEAM_IDENTITY_ENABLED='0',
        TBM_MVP_MODEL_KEY_FILE=str(args.tbm_key_file.resolve()),
        TBM_MVP_MODEL_ENDPOINT='http://127.0.0.1:8054/v1/chat/completions',
        TBM_MVP_MODEL_ALIAS='tbm-qwen7b-q4km')
    with httpx.Client(trust_env=False, timeout=10) as c:
        c.get('http://127.0.0.1:8062/health').raise_for_status()
        c.get('http://127.0.0.1:8054/health').raise_for_status()
        model = c.get('http://127.0.0.1:8062/v1/models').json()['data'][0]['id']
    provider = LocalChatProvider(base_url='http://127.0.0.1:8062/v1', model=model,
        egress_reviewed=True, timeout=180, max_tokens=1600, structured_schema=True)
    app = create_demo(root=args.root, origin=args.origin, draft_provider=provider, frontend_dir=args.frontend_dir, prewarm=True)
    uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False)


if __name__ == '__main__':
    main()
