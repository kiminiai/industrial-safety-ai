import copy
import httpx
from fastapi.testclient import TestClient
from app.qr_quality import equipment_guard
from app.public_password_gateway import create_public_gateway,ORIGIN

def row(gear,id='a'):
    return {'candidate_id':id,'representative_document_id':id,'risk_factor':gear+' 운반 위험','supporting_documents':[{'metadata':{'equipment':gear}}]}

def test_guard_does_not_invent_a_conveyor_case():
    body={'items':[row('수동 대차')],'counts':{},'diagnostics':{'documents':[{'representative_document_id':'a'}]}}
    original=copy.deepcopy(body);out=equipment_guard(body,'컨베이어 택배 분류')
    assert out['items']==[] and out['state']=='no_results'
    assert out['diagnostics']['documents'][0]['disposition']=='qr_equipment_mismatch'
    assert body==original

def test_keeps_matching_ids_and_blocks_mixed_support():
    a=row('수동 운반 대차');b=row('수동 대차','b');b['supporting_documents'].append({'metadata':{'equipment':'지게차'}})
    out=equipment_guard({'items':[a,b]},'수동 대차 운반')
    assert out['items']==[dict(a,rank=1)]

def test_ambiguous_or_negative_query_is_not_guessed():
    body={'items':[row('수동 대차')]}
    for q in ['지게차와 수동 대차','지게차 사용하지 않음','장비 없음']:
        assert equipment_guard(body,q) is body

def test_current_token_skips_all_old_status_calls(tmp_path):
    (tmp_path/'index.html').write_text('<html>test</html>');calls=[]
    def upstream(req):
        calls.append((req.url.port,req.url.path))
        if req.url.path.endswith('/auth/me'):return httpx.Response(200,json={'role':'worker'})
        if req.url.path=='/tbm/api/status':return httpx.Response(200,json={'token':'current' if req.url.port==8086 else 'old'})
        return httpx.Response(200,json={'ok':True})
    app=create_public_gateway(api_origin='http://127.0.0.1:8005',project_key='test',frontend=tmp_path,tbm_origin='http://127.0.0.1:8086',legacy_tbm_origin='http://127.0.0.1:8057',transport=httpx.MockTransport(upstream))
    with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',1234)) as c:
        h={'Origin':ORIGIN,'Authorization':'Bearer authorized','X-TBM-Token':'current'}
        assert c.post('/tbm/api/search',headers=h,json={'work_text':'적재'}).status_code==200
        assert [x for x in calls if x[1]=='/tbm/api/status']==[(8086,'/tbm/api/status')]
        calls.clear();h['X-TBM-Token']='old'
        assert c.post('/tbm/api/search',headers=h,json={}).status_code==200
        assert calls[-1][0]==8084


def test_missing_equipment_returns_editable_error_not_empty_success(tmp_path):
    (tmp_path/'index.html').write_text('<html>test</html>')
    def upstream(req):
        if req.url.path.endswith('/auth/me'):return httpx.Response(200,json={'role':'worker'})
        return httpx.Response(200,json={'items':[row('수동 대차')],'counts':{}})
    app=create_public_gateway(api_origin='http://127.0.0.1:8005',project_key='test',frontend=tmp_path,transport=httpx.MockTransport(upstream))
    with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',1234)) as c:
        r=c.post('/api/v1/search/risk-candidates',headers={'Origin':ORIGIN,'Authorization':'Bearer valid'},json={'query':'컨베이어 택배 분류'})
        assert r.status_code==422
        assert r.json()['error']['code']=='QR_EQUIPMENT_EVIDENCE_NOT_FOUND'
