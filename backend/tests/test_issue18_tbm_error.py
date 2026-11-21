import json,re
import httpx,pytest
from fastapi.testclient import TestClient
from app.tbm_preview_errors import preview_error_response
from app.team_continuity import create_router
from app.public_password_gateway import create_public_gateway,ORIGIN

DETAIL='교육 내용과 근거 연결을 검증하지 못했습니다. 저장하지 않았습니다. 교육 내용·인용 검증 실패 [synthetic-ref-action4]: '+('합성 내부 검증 문장 / '*200)

@pytest.mark.parametrize('status,code',[(500,'TBM_EDUCATION_VALIDATION_FAILED'),(502,'TBM_EDUCATION_VALIDATION_FAILED'),(503,'TBM_EDUCATION_UNAVAILABLE'),(504,'TBM_EDUCATION_TIMEOUT')])
def test_bounded_friendly_message_keeps_failure_and_private_correlation(status,code,caplog):
    r=preview_error_response('tbm/api/preview',status,json.dumps({'detail':DETAIL}).encode())
    data=json.loads(r.body)
    assert r.status_code==status and len(data['detail'])<130
    assert data['error_code']==code and re.fullmatch(r'TBM-[0-9a-f]{12}',data['error_id'])
    assert data['error_id']in data['detail'] and r.headers['x-tbm-error-id']==data['error_id']
    assert 'synthetic-ref'not in r.body.decode() and '합성 내부 검증'not in data['detail']
    assert 'synthetic-ref-action4'in caplog.text and data['error_id']in caplog.text
    assert not any(k in data for k in ('lesson','preview_id','education_ready'))

@pytest.mark.parametrize('path,status',[('api/v1/drafts',502),('tbm/api/documents',502),('tbm/api/preview',200),('tbm/api/preview',401),('tbm/api/preview',403),('tbm/api/preview',422)])
def test_other_routes_and_validation_responses_untouched(path,status):
    assert preview_error_response(path,status,b'original')is None

def test_unstructured_server_error_does_not_leak_html_or_crash():
    data=json.loads(preview_error_response('tbm/api/preview',502,b'<html>synthetic-secret</html>').body)
    assert data['error_code']=='TBM_EDUCATION_FAILED' and 'synthetic-secret'not in data['detail']

def test_main_router_sanitizes_legacy_worker_failure_without_changing_success():
    def upstream(req):
        if req.url.path=='/tbm/api/status':return httpx.Response(200,json={'database':'mysql','token':'worker-'+str(req.url.port)})
        if req.url.path=='/tbm/api/preview':return httpx.Response(502,headers={'Content-Type':'application/json'},stream=httpx.ByteStream(json.dumps({'detail':DETAIL}).encode()))
        return httpx.Response(200,stream=httpx.ByteStream(b'unchanged'))
    with TestClient(create_router(port=8067,api_target='http://127.0.0.1:8066',tbm_target='http://127.0.0.1:8057',frontend_from_api=True,transport=httpx.MockTransport(upstream)))as c:
        for port in (8040,8041,8047,8048,8049,8057):
            r=c.post('/tbm/api/preview',headers={'X-TBM-Token':'worker-'+str(port)})
            assert r.status_code==502 and r.json()['error_code']=='TBM_EDUCATION_VALIDATION_FAILED'
            assert 'synthetic-ref'not in r.text
        assert c.get('/assets/existing.js').content==b'unchanged'

def test_qr_preserves_auth_boundary_and_shortens_tbm_error(tmp_path):
    (tmp_path/'index.html').write_text('same-ui')
    def upstream(req):
        if req.url.path.endswith('/auth/me'):return httpx.Response(200 if req.headers.get('authorization')=='Bearer valid'else 401,json={'role':'worker'})
        if req.url.path=='/tbm/api/status':return httpx.Response(200,json={'token':'private-tbm-token'})
        return httpx.Response(502,json={'detail':DETAIL})
    app=create_public_gateway(api_origin='http://127.0.0.1:8005',project_key='synthetic-key',frontend=tmp_path,
        tbm_origin='http://127.0.0.1:8057',transport=httpx.MockTransport(upstream))
    with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',1234))as c:
        headers={'Origin':ORIGIN}
        assert c.post('/tbm/api/preview',headers=headers,json={}).status_code==401
        r=c.post('/tbm/api/preview',headers={**headers,'Authorization':'Bearer valid'},json={})
        assert r.status_code==502 and r.json()['error_code']=='TBM_EDUCATION_VALIDATION_FAILED'
        assert 'synthetic-ref'not in r.text
