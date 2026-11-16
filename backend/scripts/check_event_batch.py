"""Actual HTTPS/MySQL synthetic batch verification; no business writes or messages."""
import argparse,json,time,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import httpx


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--origin',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from urllib.parse import urlsplit
    parsed=urlsplit(args.origin)
    if parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.port:
        raise ValueError('Use a team HTTPS origin')
    token=uuid.uuid4().hex;stamp=int(time.time());version='batch-verification-'+token
    base=dict(event_id='page-'+token,session_id='session-'+token,attempt_id='attempt-'+token,
        flow_id='assessment',flow_version=version,ui_version='batch-api-v1',step_id='a',step_visit_id='visit-'+token,
        event_index=1,event_type='page_enter',page_id='assessment_input',occurred_at=stamp,elapsed_ms=0,active_ms=0,outcome='open')
    second=base|dict(event_id='click-'+token,event_index=2,event_type='button_click',target='search_hazards')
    with httpx.Client(base_url=args.origin,headers={'Origin':args.origin},trust_env=False,timeout=30) as client:
        def send(_):return client.post('/api/v1/telemetry/events/batch',json={'events':[base,second]})
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(send,range(4)))
        assert all(r.status_code==200 for r in results),[r.status_code for r in results]
        assert sum(r.json()['saved_count'] for r in results)==2
        assert sum(r.json()['duplicate_count'] for r in results)==6
        assert client.post('/api/v1/telemetry/events',json=base).json()['duplicate'] is True
        third=base|dict(event_id='rollback-'+token,event_index=3,event_type='active_time',elapsed_ms=5000,active_ms=3000)
        conflict=base|dict(elapsed_ms=1)
        failed=client.post('/api/v1/telemetry/events/batch',json={'events':[third,conflict]})
        assert failed.status_code==409 and 'events[1]' in failed.json()['error']['message']
        params=dict(from_ts=stamp-2,to_ts=int(time.time())+2,flow_version=version)
        stored=client.get('/api/v1/admin/telemetry/events',params=params)
        assert stored.status_code==200 and len(stored.json()['items'])==2
        assert stored.json()['items'][1]['target']=='search_hazards'
        csv=client.get('/api/v1/admin/telemetry/events.csv',params=params)
        assert csv.status_code==200 and 'search_hazards' in csv.content.decode('utf-8-sig')
        invalid=client.post('/api/v1/telemetry/events/batch',json={'events':[third,base|{'active_ms':True}]})
        assert invalid.status_code==422
        args.output.parent.mkdir(parents=True,exist_ok=True)
        report=dict(completed=True,concurrent_requests=4,new_rows=2,duplicate_deliveries=6,
            single_endpoint_compatible=True,atomic_rollback_verified=True,page_button_export_verified=True,
            scope='team_https_synthetic_only',business_database_written=False,notifications_sent=False)
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
