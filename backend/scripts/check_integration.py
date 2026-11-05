"""Read-only HTTP contract inspection. No model calls, DB writes or UI-completion claims."""
import argparse
import json
import os
from urllib.parse import urlsplit
import httpx

REQUIRED = {
 '/health':{'get'}, '/ready':{'get'}, '/api/v1/capabilities':{'get'}, '/api/v1/data/summary':{'get'},
 '/api/v1/sites':{'get','post'}, '/api/v1/hazards':{'get'}, '/api/v1/hazards/{catalog_id}':{'get'},
 '/api/v1/sources/chunks/{chunk_id}':{'get'}, '/api/v1/search':{'get'},
 '/api/v1/search/clarify':{'post'}, '/api/v1/search/refine':{'post'}, '/api/v1/drafts':{'post'},
 '/api/v1/drafts/{run_id}':{'get'}, '/api/v1/assessments':{'get','post'},
 '/api/v1/assessments/{assessment_id}':{'get','put'},
 '/api/v1/assessments/{assessment_id}/revisions':{'get'},
 '/api/v1/assessments/{assessment_id}/revisions/{version}':{'get'},
}
MAX_RESPONSE_BYTES = 1024*1024


def checked_origin(value):
    p=urlsplit(value)
    if (p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or
        p.fragment or p.path not in ('','/') or
        (p.scheme=='http' and p.hostname not in ('localhost','127.0.0.1','::1'))):
        raise ValueError('Use HTTPS root or HTTP loopback without credentials.')
    _=p.port
    return value.rstrip('/')


def get_json(client,path,token=None):
    headers={'Accept':'application/json'}
    if token: headers['X-Project-Key']=token
    try:
        with client.stream('GET',path,headers=headers) as response:
            if response.status_code!=200: return None,f'HTTP_{response.status_code}'
            payload=bytearray()
            for chunk in response.iter_bytes():
                payload.extend(chunk)
                if len(payload)>MAX_RESPONSE_BYTES:return None,'RESPONSE_TOO_LARGE'
        data=json.loads(payload)
        return (data,None) if isinstance(data,dict) else (None,'INVALID_RESPONSE')
    except (httpx.HTTPError,ValueError,UnicodeError):return None,'TRANSPORT_OR_PROTOCOL_ERROR'


def inspect_runtime(client,token,frontend_origin=None):
    values,checks={},{}
    for name,path,protected in [('health','/health',False),('database','/ready',False),
      ('capabilities','/api/v1/capabilities',True),('source_counts','/api/v1/data/summary',True),
      ('contract','/openapi.json',False)]:
        value,error=get_json(client,path,token if protected else None)
        values[name]=value or {};checks[name]={'ok':error is None,'error':error}
    checks['health']['ok'] &= values['health'].get('status')=='ok'
    checks['database']['ok'] &= values['database'].get('status')=='ready'
    paths=values['contract'].get('paths',{})
    missing=[f'{m.upper()} {p}' for p,methods in REQUIRED.items() for m in sorted(methods)
      if not isinstance(paths,dict) or not isinstance(paths.get(p),dict) or m not in paths[p]]
    checks['contract'].update(ok=checks['contract']['ok'] and not missing,missing_operations=missing)
    caps=values['capabilities'];storage=caps.get('storage');count=values['source_counts'].get('source_records')
    mysql=checks['database']['ok'] and storage=='mysql';search=caps.get('search_connected') is True
    model_state=caps.get('model_status',{})
    configured=(model_state.get('configured') if isinstance(model_state,dict) else False)
    if 'model_status' not in caps:configured=caps.get('model_connected') is True
    cors={'status':'not_requested'}
    if frontend_origin is not None:
        try:
            r=client.options('/api/v1/assessments',headers={'Origin':frontend_origin,
              'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type,x-project-key,idempotency-key'})
            passed=r.status_code==200 and r.headers.get('access-control-allow-origin')==frontend_origin
            cors={'status':'passed' if passed else 'blocked','status_code':r.status_code}
        except httpx.HTTPError: cors={'status':'transport_failed'}
    ok=all(c['ok'] for c in checks.values()) and mysql and search and type(count) is int and count>0 and cors['status'] in ('not_requested','passed')
    return {'inspection':'mysql_search_read_path_ready' if ok else 'incomplete','checks':checks,
      'storage':storage,'source_records':count if type(count) is int else None,'mysql_ready':mysql,
      'search_provider_loaded':search,'model_configured':configured is True,'model_transport_tested':False,
      'frontend_cors':cors,'frontend_screen_integration':'not_verified','database_writes_requested':False,
      'search_quality_evaluated':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000');parser.add_argument('--frontend-origin')
    args=parser.parse_args(argv)
    try:
        base=checked_origin(args.base_url);origin=checked_origin(args.frontend_origin) if args.frontend_origin else None
        token=os.environ.get('BACKEND_API_KEY','')
        if len(token)<32 or not all(33<=ord(c)<=126 for c in token):raise ValueError('Temporary key required.')
        with httpx.Client(base_url=base,timeout=5,trust_env=False,follow_redirects=False) as client:
            result=inspect_runtime(client,token,origin)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
        return 0 if result['inspection']=='mysql_search_read_path_ready' else 2
    except (ValueError,OSError,httpx.HTTPError):
        print(json.dumps({'inspection':'not_run_or_invalid_configuration','database_writes_requested':False}))
        return 2


if __name__=='__main__':raise SystemExit(main())
