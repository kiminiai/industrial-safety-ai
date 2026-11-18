"""Read-only checks for deployed Tailnet identity, notifications and page-time storage."""
import argparse
import json
import time
from pathlib import Path
import httpx
from sqlalchemy import select
from app.access_store import AccessStore,users


def inspect_access(private_path,team_path,*,transport=None,store_factory=AccessStore):
    private=json.loads(Path(private_path).read_text(encoding='utf-8-sig'))
    team=json.loads(Path(team_path).read_text(encoding='utf-8-sig'))
    from urllib.parse import urlsplit
    public=urlsplit(team['public_origin']);api=urlsplit(team['api_origin'])
    if (public.scheme!='https' or not (public.hostname or '').endswith('.ts.net')
        or public.path or public.query or public.fragment or public.username is not None or public.password is not None or public.port not in (None,443)
        or api.scheme!='http' or api.hostname!='127.0.0.1' or not api.port
        or api.path or api.query or api.fragment or api.username is not None or api.password is not None):raise ValueError('Invalid local service origins')
    checks={};store=store_factory(private['auth_database_url'])
    try:
        try:store.check_ready();checks['access_database_schema']='ok'
        except Exception:checks['access_database_schema']='unavailable'
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=10,transport=transport) as c:
            def fetch(url,**kwargs):
                try:
                    response=c.get(url,**kwargs)
                    return response.status_code,response.json()
                except (httpx.HTTPError,ValueError):return None,{}
            status,caps=fetch(team['api_origin']+'/api/v1/capabilities',headers={'X-Project-Key':private['api_key']})
            mode=caps.get('user_access',{}) if isinstance(caps,dict) else {}
            checks['tailscale_identity_mode']='ok' if status==200 and mode.get('configured') is True and mode.get('identity_mode') in ('tailscale','tailscale_or_password') else 'mismatch'
            # Enforced per-user checks still accept signed Tailnet identity in hybrid mode.
            checks['legacy_workflow_preserved']='ok' if (mode.get('identity_mode') in ('tailscale','tailscale_or_password')
                and mode.get('password_login_required') is not True and type(mode.get('workflow_enforced')) is bool) else 'mismatch'
            status,me=fetch(team['public_origin']+'/api/v1/auth/me')
            valid=status==200 and isinstance(me,dict) and me.get('role') in ('admin','worker','developer')
            checks['https_identity']='ok' if valid else 'unavailable'
            matches=False
            if valid and checks['access_database_schema']=='ok':
                with store.engine.connect() as connection:
                    row=connection.execute(select(users).where(users.c.user_id==me.get('user_id'),users.c.active==1)).mappings().first()
                matches=bool(row and row['username']==me.get('username') and row['role']==me['role']
                    and row['username'].casefold() in {login.casefold() for login in team['allowed_logins']})
            checks['identity_matches_active_database']='ok' if matches else 'mismatch'
            status,inbox=fetch(team['public_origin']+'/api/v1/notifications')
            checks['private_inbox']='ok' if status==200 and isinstance(inbox,dict) and isinstance(inbox.get('items'),list) and type(inbox.get('unread_count')) is int else 'unavailable'
            stamp=int(time.time())
            status,summary=fetch(team['public_origin']+'/api/v1/admin/telemetry/summary',params={'from_ts':stamp-60,'to_ts':stamp+1})
            if valid and me['role'] in ('admin','worker'):good=status==403
            else:good=(valid and status==200 and isinstance(summary,dict) and isinstance(summary.get('items'),list)
                and summary.get('measurement')=='client_reported' and summary.get('automatic_dropout_inference') is False)
            checks['telemetry_summary_authorization']='ok' if good else 'mismatch'
            status,spec=fetch(team['api_origin']+'/openapi.json')
            routes=spec.get('paths',{}) if isinstance(spec,dict) else {}
            checks['telemetry_collection_contract']='ok' if status==200 and 'put' in routes.get('/api/v1/telemetry/visits',{}) else 'unavailable'
        return {'ready':all(value=='ok' for value in checks.values()),'checks':checks,
                'database_writes_requested':False,'notifications_sent':False,'browser_workflow_tested':False,
                'model_inference_tested':False,'team_member_devices_tested':False}
    finally:store.engine.dispose()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-config',required=True,type=Path);parser.add_argument('--team-config',required=True,type=Path)
    args=parser.parse_args()
    try:
        result=inspect_access(args.private_config,args.team_config);print(json.dumps(result,ensure_ascii=False));return 0 if result['ready'] else 2
    except Exception:
        print('{"ready":false,"private_details_redacted":true}');return 2


if __name__=='__main__':raise SystemExit(main())
