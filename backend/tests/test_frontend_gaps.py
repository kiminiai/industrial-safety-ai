import csv
import io
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.db import Database
from app.assessment_csv import safe_cell
from conftest import KEY


def test_site_update_conflict_preserves_saved_assessment(client, assessment_payload):
    doc = client.post('/api/v1/assessments', json=assessment_payload,
                      headers={'Idempotency-Key':'site-assessment-001'}).json()
    sid = assessment_payload['site_id']
    old = client.get(f'/api/v1/sites/{sid}').json()
    payload = {'name':'변경 현장', 'location':None,
               'expected_name':old['name'], 'expected_location':old['location']}
    changed = client.put(f'/api/v1/sites/{sid}', json=payload)
    assert changed.status_code == 200
    assert changed.json()['site_id'] == sid
    assert changed.json()['created_at'] == old['created_at']
    conflict = client.put(f'/api/v1/sites/{sid}', json={**payload,'name':'덮어쓰기'})
    assert conflict.status_code == 409
    assert conflict.json()['error']['code'] == 'SITE_CONFLICT'
    assert client.get(f'/api/v1/sites/{sid}').json()['name'] == '변경 현장'
    assert client.get(f'/api/v1/assessments/{doc["assessment_id"]}').json()['version'] == doc['version']


def test_site_null_and_missing_fields(client):
    site = client.post('/api/v1/sites', json={'name':'현장'}).json()
    url = f'/api/v1/sites/{site["site_id"]}'
    assert client.put(url,json={'name':'수정','expected_name':'현장'}).status_code == 422
    assert client.put(url,json={'name':'수정','location':'새 주소','expected_name':'현장','expected_location':None}).status_code == 200
    assert client.get('/api/v1/sites/missing').status_code == 404
    assert client.put('/api/v1/sites/missing',json={'name':'수정','expected_name':'현장','expected_location':None}).status_code == 404
    assert client.get(url, headers={'X-Project-Key':'wrong'}).status_code == 401


@pytest.mark.parametrize('value', ['=1+1','+SUM(A1)','-1','@SUM(A1)',' \t=1','\ufeff=1','\nplain','\tplain'])
def test_csv_formula_escape(value):
    assert safe_cell(value) == "'" + value


def test_csv_saved_version_roundtrip_and_readonly(client, assessment_payload, monkeypatch):
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED','1')
    assessment_payload['tasks'][0]['risk_items'][0]['hazard'] = '=1+1'
    assessment_payload['tasks'][0]['description'] = '한글, 쉼표 "인용"\n다음 줄'
    doc = client.post('/api/v1/assessments',json=assessment_payload,
                      headers={'Idempotency-Key':'csv-assessment-001'}).json()
    with TestClient(create_app(database=client.app.state.repository.db,api_key=KEY),
                    headers={'X-Project-Key':KEY}) as enabled:
        url = f'/api/v1/assessments/{doc["assessment_id"]}/export.csv'
        assert enabled.get(url).status_code == 422
        assert enabled.get(url,params={'expected_version':doc['version']+1}).status_code == 409
        response = enabled.get(url,params={'expected_version':doc['version']})
        assert response.status_code == 200
        assert response.content.startswith(b'\xef\xbb\xbf')
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'),newline='')))
        assert len(rows) == 2
        assert rows[1][8] == assessment_payload['tasks'][0]['description']
        assert rows[1][10] == "'=1+1"
        assert rows[1][0] == doc['assessment_id']
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['x-assessment-warning-count']
        assert enabled.get(url,params={'expected_version':1},headers={'X-Project-Key':'wrong'}).status_code == 401
        after = enabled.get(f'/api/v1/assessments/{doc["assessment_id"]}').json()
        assert after['version'] == doc['version']
        assert after['tasks'][0]['risk_items'][0]['hazard'] == '=1+1'


def test_csv_disabled_and_draft(client, assessment_payload, monkeypatch):
    assessment_payload['document_state'] = 'draft'
    doc = client.post('/api/v1/assessments',json=assessment_payload,
                      headers={'Idempotency-Key':'csv-assessment-002'}).json()
    url = f'/api/v1/assessments/{doc["assessment_id"]}/export.csv?expected_version=1'
    assert client.get(url).status_code == 503
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED','1')
    with TestClient(create_app(database=client.app.state.repository.db,api_key=KEY),headers={'X-Project-Key':KEY}) as enabled:
        assert enabled.get(url).json()['error']['code'] == 'EXPORT_REQUIRES_SAVED_DOCUMENT'
