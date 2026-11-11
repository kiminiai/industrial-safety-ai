"""Contract tests only: mock diagnostics never establish real service integration."""
import importlib.util
import json
from pathlib import Path
import httpx
import pytest
from app.main import create_app
from app.db import Database
from fastapi.testclient import TestClient
from conftest import KEY
spec=importlib.util.spec_from_file_location('inspection',Path(__file__).resolve().parents[1]/'scripts/check_integration.py')
checker=importlib.util.module_from_spec(spec);spec.loader.exec_module(checker)

@pytest.mark.parametrize('origin',['http://localhost:5173','http://127.0.0.1:5173','http://localhost:3000','http://127.0.0.1:3000'])
def test_allowed_preflight(client,origin):
    r=client.options('/api/v1/assessments',headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type,x-project-key,idempotency-key'})
    assert r.status_code==200 and r.headers['access-control-allow-origin']==origin

def test_other_origin_rejected(client):
    assert client.options('/api/v1/assessments',headers={'Origin':'https://unapproved.example','Access-Control-Request-Method':'POST'}).status_code==400

def test_browser_reads_retry_and_trace_headers(client):
    r=client.get('/api/v1/capabilities',headers={'Origin':'http://localhost:5173'})
    assert {'x-request-id','retry-after'} <= {x.strip().lower() for x in r.headers['access-control-expose-headers'].split(',')}

def test_config_not_reachability(tmp_path):
    class Provider:
        name='synthetic-config-only';local_only=True
        async def generate(self,**kw):raise AssertionError('Must not call')
    db=Database.for_test(tmp_path/'cfg.db')
    try:
        with TestClient(create_app(database=db,api_key=KEY,draft_provider=Provider()),headers={'X-Project-Key':KEY}) as c:
            caps=c.get('/api/v1/capabilities').json()
            assert caps['model_connected'] is True
            assert caps['model_status']=={'configured':True,'reachability':'not_probed','quality_validated':False}
    finally:db.close()

def test_all_contract_routes_exist(client):
    paths=client.get('/openapi.json').json()['paths']
    assert sum(map(len,checker.REQUIRED.values()))==25
    for path,methods in checker.REQUIRED.items():assert methods <= paths[path].keys()

def test_no_write_and_no_sqlite_promotion(client):
    repo=client.app.state.repository;before=repo.summary()
    report=checker.inspect_runtime(client,KEY,'http://localhost:5173')
    assert report['inspection']=='incomplete' and not report['mysql_ready']
    assert report['frontend_cors']['status']=='passed'
    assert report['frontend_screen_integration']=='not_verified' and not report['model_transport_tested']
    assert repo.summary()==before and KEY not in json.dumps(report)

@pytest.mark.parametrize('v',['http://external.example','http://u:p@127.0.0.1:8000','ftp://127.0.0.1','http://127.0.0.1/api/v1','https://x.test?key=x','https://x.test#secret'])
def test_reject_origin(v):
    with pytest.raises(ValueError):checker.checked_origin(v)

@pytest.mark.parametrize('v',['http://127.0.0.1:8000','http://localhost:8000/','http://[::1]:8000','https://approved.example'])
def test_valid_origin(v):assert checker.checked_origin(v)==v.rstrip('/')

def test_no_key_not_run(monkeypatch,capsys):
    monkeypatch.setenv('BACKEND_API_KEY','private-short')
    assert checker.main([])==2 and 'private-short' not in capsys.readouterr().out

def test_upstream_body_not_echoed():
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(lambda r:httpx.Response(500,text='SECRET'))) as c:
        assert checker.get_json(c,'/ready')==(None,'HTTP_500')

def test_response_bounded(monkeypatch):
    monkeypatch.setattr(checker,'MAX_RESPONSE_BYTES',5)
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'long':'x'*100}))) as c:
        assert checker.get_json(c,'/ready')[1]=='RESPONSE_TOO_LARGE'

def test_mock_ready_not_claim_ui_or_model():
    calls=[]
    def transport(r):
        calls.append(r.method)
        data={'/health':{'status':'ok'},'/ready':{'status':'ready'},'/api/v1/capabilities':{'storage':'mysql','search_connected':True,'model_connected':True},'/api/v1/data/summary':{'source_records':2},'/openapi.json':{'paths':{p:{m:{} for m in ms} for p,ms in checker.REQUIRED.items()}}}
        return httpx.Response(200,json=data[r.url.path])
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(transport)) as c:report=checker.inspect_runtime(c,KEY)
    assert report['inspection']=='mysql_search_read_path_ready'
    assert not report['model_transport_tested'] and report['frontend_screen_integration']=='not_verified'
    assert set(calls)=={'GET'}


def test_workflow_flags_and_blockers_never_promote_configuration_to_e2e(client):
    report=checker.inspect_runtime(client,KEY,'http://localhost:5173')
    assert report['workflow']=={'candidate_window_enabled':True,'assessment_preview_enabled':True,
        'input_checks_enabled':True,'excel_export_enabled':False}
    assert {'MYSQL_NOT_READY','SEARCH_NOT_CONNECTED','LOCAL_MODEL_NOT_CONFIGURED','EXCEL_EXPORT_DISABLED',
        'MODEL_GENERATION_NOT_VERIFIED','FRONTEND_SCREEN_NOT_VERIFIED'}<=set(report['blockers'])
    assert report['end_to_end_verified'] is False
    assert len(report['frontend_cors']['operations'])==8
    assert report['frontend_cors']['download_headers_readable'] is True


@pytest.mark.parametrize('blocked_path',[operation[0] for operation in checker.CORS_OPERATIONS])
def test_each_browser_operation_must_pass_not_only_create(blocked_path):
    calls=[]
    def respond(request):
        calls.append(request.method)
        if request.method=='GET':
            return httpx.Response(200,headers={'Access-Control-Allow-Origin':'http://localhost:5173',
                'Access-Control-Expose-Headers':','.join(checker.REQUIRED_EXPOSED_HEADERS)})
        headers={'Access-Control-Allow-Origin':'http://localhost:5173',
            'Access-Control-Allow-Methods':request.headers['Access-Control-Request-Method'],
            'Access-Control-Allow-Headers':request.headers['Access-Control-Request-Headers']}
        return httpx.Response(400 if request.url.path==blocked_path else 200,headers=headers)
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(respond)) as client:
        report=checker.inspect_cors(client,KEY,'http://localhost:5173')
    assert report['status']=='blocked'
    assert len([x for x in report['operations'] if not x['ok']])==1
    assert set(calls)=={'GET','OPTIONS'} and KEY not in json.dumps(report)


def test_download_headers_are_required_even_when_all_preflights_pass():
    def respond(request):
        if request.method=='GET':
            return httpx.Response(200,headers={'Access-Control-Allow-Origin':'http://localhost:5173',
                'Access-Control-Expose-Headers':'x-request-id,retry-after'})
        return httpx.Response(200,headers={'Access-Control-Allow-Origin':'http://localhost:5173',
            'Access-Control-Allow-Methods':request.headers['Access-Control-Request-Method'],
            'Access-Control-Allow-Headers':request.headers['Access-Control-Request-Headers']})
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(respond)) as client:
        report=checker.inspect_cors(client,KEY,'http://localhost:5173')
    assert all(x['ok'] for x in report['operations'])
    assert report['status']=='blocked' and not report['download_headers_readable']
