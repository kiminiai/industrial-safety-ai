from app.db import Database
import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.ingest import HEADERS, ingest

KEY='synthetic-test-only-project-token-0000001'

@pytest.fixture
def source_bundle():
    rows=[
        dict(zip(HEADERS,['SYN-001','가상 이동작업','가상 접촉 위험','가상 유형',None,'가상 대책','미평가','가상 산정 없음'])),
        dict(zip(HEADERS,['SYN-002','가상 점검작업','가상 낙하 위험','가상 유형','가상 현재조치',None,'하','가상 기준'])),
    ]
    return {'source_name':'synthetic-test-fixture.xlsx','sheet_name':'synthetic',
            'sha256':hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest(),
            'headers':HEADERS,'records':rows}

@pytest.fixture
def client(tmp_path,source_bundle):
    app=create_app(database=Database.for_test(tmp_path/'test.sqlite3'),api_key=KEY)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        ingest(app.state.repository.db,source_bundle)
        yield c

@pytest.fixture
def assessment_payload(client):
    site=client.post('/api/v1/sites',json={'name':'테스트 현장','location':'가상 위치'}).json()
    cat=client.get('/api/v1/hazards').json()['items'][0]
    return {'site_id':site['site_id'],'title':'가상 평가표','document_state':'saved',
            'tasks':[{'name':'가상 작업','description':'시험용 입력','risk_items':[
                {'hazard':'가상 위험요인','catalog_id':cat['catalog_id'],
                 'measures':[{'text':'사용자가 입력한 가상 대책'}]}]}]}
