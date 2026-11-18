"""Authenticated synthetic Batch verification; no business writes or messages."""
import argparse
import csv
import io
import json
import time
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
from scripts.check_role_login import checked


def verify(client, accounts):
    if sorted(a['role'] for a in accounts)!=['admin','developer','worker']:
        raise ValueError('Use one existing private account for each verification role.')
    headers={}
    try:
        for account in accounts:
            login=checked(client.post('/api/v1/auth/login',json={k:account[k] for k in ('username','password','role')}))
            headers[account['role']]={'Authorization':'Bearer '+login['access_token']}
            assert login['user']['role']==account['role']
        tag=uuid.uuid4().hex;stamp=int(time.time());version='batch-verification-'+tag
        base=dict(event_id='page-'+tag,session_id='session-'+tag,attempt_id='attempt-'+tag,
            flow_id='assessment',flow_version=version,ui_version='batch-api-v1',step_id='a',step_visit_id='visit-'+tag,
            event_index=1,event_type='page_enter',page_id='assessment_input',occurred_at=stamp,
            elapsed_ms=0,active_ms=0,outcome='open')
        second=base|dict(event_id='click-'+tag,event_index=2,event_type='button_click',target='search_hazards')
        def send(_):
            return checked(client.post('/api/v1/telemetry/events/batch',headers=headers['worker'],json={'events':[base,second]}))
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(send,range(4)))
        assert sum(r['saved_count'] for r in results)==2
        assert sum(r['duplicate_count'] for r in results)==6
        assert checked(client.post('/api/v1/telemetry/events',headers=headers['worker'],json=base))['duplicate'] is True
        third=base|dict(event_id='rollback-'+tag,event_index=3,event_type='active_time',elapsed_ms=5000,active_ms=3000)
        conflict=base|dict(elapsed_ms=1)
        failed=checked(client.post('/api/v1/telemetry/events/batch',headers=headers['worker'],json={'events':[third,conflict]}),409)
        assert 'events[1]' in failed['error']['message']
        params=dict(from_ts=stamp-2,to_ts=int(time.time())+2,flow_version=version)
        path='/api/v1/admin/telemetry/events'
        for role in ('admin','worker'):
            for suffix in ('','.csv'):
                checked(client.get(path+suffix,headers=headers[role],params=params),403)
        stored=checked(client.get(path,headers=headers['developer'],params=params))
        assert len(stored['items'])==2 and stored['next_after'] is None
        assert {e['event_id'] for e in stored['items']}=={base['event_id'],second['event_id']}
        assert next(e for e in stored['items'] if e['event_id']==second['event_id'])['target']=='search_hazards'
        exported=client.get(path+'.csv',headers=headers['developer'],params=params)
        assert exported.status_code==200
        rows=list(csv.DictReader(io.StringIO(exported.content.decode('utf-8-sig'))))
        assert {r['event_id'] for r in rows}=={base['event_id'],second['event_id']}
        checked(client.post('/api/v1/telemetry/events/batch',headers=headers['worker'],
                            json={'events':[third,base|{'active_ms':True}]}),422)
        assert checked(client.get(path,headers=headers['developer'],params=params))==stored
        return dict(completed=True,concurrent_requests=4,new_rows=2,duplicate_deliveries=6,
            single_endpoint_compatible=True,atomic_rollback_verified=True,page_button_export_verified=True,
            invalid_batch_no_partial_write=True,admin_worker_read_denied=True,measurement_reader_role='developer',
            flow_version=version,scope='team_https_synthetic_only',business_database_written=False,
            notifications_sent=False,model_called=False,credentials_printed=False)
    finally:
        for value in headers.values():
            checked(client.post('/api/v1/auth/logout',headers=value))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--runtime-dir',type=Path,required=True)
    parser.add_argument('--developer-accounts',type=Path,required=True)
    args=parser.parse_args()
    p=urlsplit(args.origin)
    if p.scheme!='https' or not (p.hostname or '').endswith('.ts.net') or p.path or p.query or p.fragment or p.username or p.password or p.port:
        raise ValueError('Use a team HTTPS origin')
    accounts=json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8-sig'))['accounts']
    developers=json.loads(args.developer_accounts.read_text(encoding='utf-8-sig'))['accounts']
    if sorted(a['role'] for a in accounts)!=['admin','worker'] or len(developers)!=1 or developers[0]['role']!='developer':
        raise ValueError('Use the existing private verification accounts.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as output:
        with httpx.Client(base_url=args.origin,headers={'Origin':args.origin},trust_env=False,timeout=30) as client:
            result=verify(client,accounts+developers)
        json.dump(result,output,indent=2)
    print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception:
        print('{"completed":false,"private_details_redacted":true}')
        raise SystemExit(2)
