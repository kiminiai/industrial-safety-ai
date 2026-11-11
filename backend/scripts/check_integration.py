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
 '/api/v1/search/candidates':{'post'},
 '/api/v1/drafts/{run_id}/assessment-preview':{'post'},
 '/api/v1/assessment-checks':{'post'},
 '/api/v1/assessments/{assessment_id}/checks':{'get'},
 '/api/v1/assessments/{assessment_id}/export.xlsx':{'get'},
 '/api/v1/assessments/{assessment_id}':{'get','put'},
 '/api/v1/assessments/{assessment_id}/revisions':{'get'},
 '/api/v1/assessments/{assessment_id}/revisions/{version}':{'get'},
}
MAX_RESPONSE_BYTES = 1024*1024
CORS_OPERATIONS = (
    ('/api/v1/search/candidates','POST','content-type,x-project-key'),
    ('/api/v1/drafts','POST','content-type,x-project-key,idempotency-key'),
    ('/api/v1/drafts/contract-check/assessment-preview','POST','content-type,x-project-key'),
    ('/api/v1/assessment-checks','POST','content-type,x-project-key'),
    ('/api/v1/assessments','POST','content-type,x-project-key,idempotency-key'),
    ('/api/v1/assessments/contract-check','PUT','content-type,x-project-key,idempotency-key'),
    ('/api/v1/assessments/contract-check/checks','GET','x-project-key'),
    ('/api/v1/assessments/contract-check/export.xlsx','GET','x-project-key'),
)
REQUIRED_EXPOSED_HEADERS = {'x-request-id','retry-after','x-assessment-warning-count',
                            'x-assessment-review-url','content-disposition'}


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


def inspect_cors(client,token,origin):
    """OPTIONS never performs the listed POST/PUT operations or creates data."""
    operations=[]
    for path,method,requested_headers in CORS_OPERATIONS:
        try:
            r=client.options(path,headers={'Origin':origin,'Access-Control-Request-Method':method,
                'Access-Control-Request-Headers':requested_headers})
            allowed_headers={x.strip().lower() for x in r.headers.get('access-control-allow-headers','').split(',')}
            allowed_methods={x.strip().upper() for x in r.headers.get('access-control-allow-methods','').split(',')}
            passed=(r.status_code==200 and r.headers.get('access-control-allow-origin')==origin
                    and method in allowed_methods and set(requested_headers.split(','))<=allowed_headers)
            operations.append({'method':method,'path':path,'ok':passed,'status_code':r.status_code})
        except httpx.HTTPError:
            operations.append({'method':method,'path':path,'ok':False,'status_code':None})
    try:
        with client.stream('GET','/api/v1/capabilities',headers={'Origin':origin,'X-Project-Key':token}) as response:
            exposed={x.strip().lower() for x in response.headers.get('access-control-expose-headers','').split(',')}
            readable=(response.status_code==200 and response.headers.get('access-control-allow-origin')==origin
                      and REQUIRED_EXPOSED_HEADERS<=exposed)
    except httpx.HTTPError:
        readable=False
    passed=all(x['ok'] for x in operations) and readable
    return {'status':'passed' if passed else 'blocked','operations':operations,'download_headers_readable':readable}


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
        cors=inspect_cors(client,token,frontend_origin)
    enabled=lambda field:isinstance(caps.get(field),dict) and caps[field].get('enabled') is True
    workflow={'candidate_window_enabled':enabled('candidate_window'),
              'assessment_preview_enabled':enabled('assessment_preview'),
              'input_checks_enabled':enabled('assessment_checks'),
              'excel_export_enabled':enabled('assessment_excel')}
    blockers=[]
    if not mysql:blockers.append('MYSQL_NOT_READY')
    if not search:blockers.append('SEARCH_NOT_CONNECTED')
    if type(count) is not int or count<1:blockers.append('SOURCE_DATA_NOT_READY')
    if missing:blockers.append('API_CONTRACT_INCOMPLETE')
    if configured is not True:blockers.append('LOCAL_MODEL_NOT_CONFIGURED')
    # Configuration and OpenAPI do not prove an actual model request succeeded.
    blockers.append('MODEL_GENERATION_NOT_VERIFIED')
    if not workflow['excel_export_enabled']:blockers.append('EXCEL_EXPORT_DISABLED')
    if cors['status']!='passed':blockers.append('FRONTEND_ORIGIN_NOT_VERIFIED')
    blockers.append('FRONTEND_SCREEN_NOT_VERIFIED')
    ok=all(c['ok'] for c in checks.values()) and mysql and search and type(count) is int and count>0 and cors['status'] in ('not_requested','passed')
    return {'inspection':'mysql_search_read_path_ready' if ok else 'incomplete','checks':checks,
      'storage':storage,'source_records':count if type(count) is int else None,'mysql_ready':mysql,
      'search_provider_loaded':search,'model_configured':configured is True,'model_transport_tested':False,
      'frontend_cors':cors,'frontend_screen_integration':'not_verified','database_writes_requested':False,
      'search_quality_evaluated':False,'workflow':workflow,'blockers':blockers,
      'end_to_end_verified':False}


def inspect_team_stack(api, ui, token):
    """Inspect the server and browser proxy separately without creating a trial or generating text."""
    checks = {}
    caps, error = get_json(api,'/api/v1/capabilities',token)
    checks['api_capabilities'] = error or 'ok'
    direct_ready, error = get_json(api,'/ready')
    checks['api_ready'] = error or ('ok' if direct_ready.get('status')=='ready' else 'not_ready')
    proxied_ready, error = get_json(ui,'/ready')
    checks['ui_ready'] = error or ('ok' if proxied_ready.get('status')=='ready' else 'not_ready')
    through_ui, error = get_json(ui,'/api/v1/capabilities')
    checks['ui_api_proxy'] = error or 'ok'
    schema, error = get_json(api,'/openapi.json')
    required = {
        '/api/v1/search/risk-candidates':'post','/api/v1/tbm/assistant':'post',
        '/api/v1/assessments/{assessment_id}/revisions/{version}':'get',
        '/api/v1/drafts/{run_id}':'get','/api/v1/field-observations/export.csv':'get',
        '/api/v1/assessments/{aid}/revisions/{version}/observations/{oid}':'put',
    }
    required.update({
        '/api/v1/drafts':'post', '/api/v1/assessments':'post',
        '/api/v1/assessments/{assessment_id}/export.xlsx':'get','/api/v1/assessments/{assessment_id}/export.csv':'get',
        '/api/v1/tbm/preparations/{tbm_id}/education.pptx':'get',
        '/api/v1/assessments/{aid}/revisions/{version}/observations':'get',
    })
    def section(data,name):
        value=(data or {}).get(name)
        return value if isinstance(value,dict) else {}
    paths=section(schema,'paths')
    missing=[path for path,method in required.items() if method not in section(paths,path)]
    checks['api_routes']=error or ('missing' if missing else 'ok')
    caps = caps or {}
    through_ui = through_ui or {}
    search = section(caps,'search')
    views=(caps,through_ui)
    checks['mysql']='ok' if all(c.get('storage')=='mysql' for c in views) else 'not_ready'
    checks['e5_candidates']='ok' if search.get('engine')=='e5' and all(
        section(c,'risk_candidates').get('enabled') is True for c in views) else 'not_ready'
    identities = ['engine','model_revision','corpus_sha256','embedding_sha256','analysis_commit']
    proxy_search=section(through_ui,'search')
    checks['matching_search_identity']='ok' if all(search.get(k) and search[k]==proxy_search.get(k) for k in identities) else 'mismatch'
    for feature in ('assessment_csv','assessment_excel','field_observations'):
        checks[feature]='ok' if all(section(c,feature).get('enabled') is True for c in views) else 'not_ready'
    for feature in ('pptx','conversational_input'):
        checks['tbm_'+feature]='ok' if all(section(c,'tbm_preparation').get(feature) is True for c in views) else 'not_ready'
    checks['model_configuration']='ok' if all(section(c,'model_status').get('configured') is True for c in views) else 'not_ready'
    return {'ready':all(v=='ok' for v in checks.values()), 'checks':checks, 'missing_routes':missing,
            'model_inference_tested':False, 'browser_workflow_tested':False, 'database_writes_requested':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000');parser.add_argument('--frontend-origin')
    parser.add_argument('--team-ui',help='Check the frontend proxy, E5, exports and field observation routes.')
    args=parser.parse_args(argv)
    try:
        base=checked_origin(args.base_url);origin=checked_origin(args.frontend_origin) if args.frontend_origin else None
        token=os.environ.get('BACKEND_API_KEY','')
        if len(token)<32 or not all(33<=ord(c)<=126 for c in token):raise ValueError('Temporary key required.')
        with httpx.Client(base_url=base,timeout=5,trust_env=False,follow_redirects=False) as client:
            if args.team_ui:
                with httpx.Client(base_url=checked_origin(args.team_ui),timeout=5,trust_env=False,follow_redirects=False) as ui:
                    result=inspect_team_stack(client,ui,token)
                print(json.dumps(result,ensure_ascii=False,indent=2))
                return 0 if result['ready'] else 2
            result=inspect_runtime(client,token,origin)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
        return 0 if result['inspection']=='mysql_search_read_path_ready' else 2
    except (ValueError,OSError,httpx.HTTPError):
        print(json.dumps({'inspection':'not_run_or_invalid_configuration','database_writes_requested':False}))
        return 2


if __name__=='__main__':raise SystemExit(main())
