"""Verify private initial admin/worker accounts over actual team HTTPS; redact credentials."""
import argparse,json
from pathlib import Path
import httpx


def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime-dir',required=True,type=Path);p.add_argument('--origin',required=True);p.add_argument('--output',required=True,type=Path);args=p.parse_args()
    from urllib.parse import urlsplit
    parsed=urlsplit(args.origin)
    if parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path or parsed.username or parsed.query or parsed.fragment or parsed.port:
        raise ValueError('Use team HTTPS origin')
    private=json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8'))
    with httpx.Client(base_url=args.origin,headers={'Origin':args.origin},trust_env=False,timeout=30) as c:
        for account in private['accounts']:
            role=account['role'];body={k:account[k] for k in ('username','password','role')}
            response=c.post('/api/v1/auth/login',json=body);assert response.status_code==200,response.status_code
            login=response.json();assert login['user']['role']==role
            assert response.headers['cache-control']=='no-store'
            h={'Authorization':'Bearer '+login['access_token']}
            assert c.get('/api/v1/auth/me',headers=h).json()['user_id']==account['user_id']
            assert c.get('/api/v1/sites',headers=h).status_code==200
            assert c.get('/api/v1/admin/overview',headers=h).status_code==(200 if role=='admin' else 403)
            if role=='worker':
                assert c.post('/api/v1/auth/login',json={**body,'role':'admin'}).status_code==401
                assert c.post('/api/v1/admin/users',headers=h,json={'username':'forbidden-test','password':'synthetic-test-password','display_name':'test','role':'admin'}).status_code==403
            assert c.post('/api/v1/auth/logout',headers=h).status_code==200
            assert c.get('/api/v1/auth/me',headers=h).status_code==401
        assert c.get('/api/v1/auth/me',headers={'Authorization':'Bearer invalid'}).status_code==401
        assert c.get('/api/v1/auth/me').status_code==200
        assert c.get('/api/v1/capabilities').json()['user_access']['workflow_enforced'] is True
    report={'completed':True,'database':private['database'],'roles_verified':['admin','worker'],
        'worker_admin_escalation_blocked':True,'revoked_tokens_rejected':True,'tailnet_fallback_on_invalid_token':False,
        'legacy_team_access_preserved':True,'passwords_logged':False}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
