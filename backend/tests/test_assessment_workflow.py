"""Synthetic tests for the additive 11/9 endpoints; no actual safety labels."""
import copy
import io
import json
import zipfile
from xml.etree import ElementTree as ET
import pytest
from fastapi.testclient import TestClient
from app.db import Database
from app.main import create_app
from app.assessment_checks import check_assessment
from app.assessment_export import build_assessment_xlsx, _text, MIME_TYPE
from app.assessment_query import list_assessments
from app.errors import DomainError
from conftest import KEY

BASE = '/api/v1/assessments'
N = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def save(client, payload, key='workflow-create-0001'):
    response = client.post(BASE, json=payload, headers={'Idempotency-Key': key})
    assert response.status_code == 201, response.text
    return response


def cells(content, sheet=1):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        root = ET.fromstring(z.read(f'xl/worksheets/sheet{sheet}.xml'))
        return {c.attrib['r']: (c.findtext('s:is/s:t', namespaces=N) if c.get('t') == 'inlineStr' else None)
                for c in root.findall('.//s:c', N)}


@pytest.mark.parametrize('current', [None, '', '   ', '\t\n'])
def test_current_measure_warning_not_autofilled(client, assessment_payload, current):
    assessment_payload['tasks'][0]['risk_items'][0]['current_measures'] = current
    before = copy.deepcopy(assessment_payload)
    response = client.post('/api/v1/assessment-checks', json=assessment_payload)
    assert response.status_code == 200
    data = response.json()
    assert 'CURRENT_MEASURES_MISSING' in [w['code'] for w in data['warnings']]
    assert data['source_modified'] is False and data['actual_measures_verified'] is False
    assert data['submission_assessed'] is False and data['safety_assessed'] is False
    assert assessment_payload == before
    assert client.get('/api/v1/data/summary').json()['assessments'] == 0


@pytest.mark.parametrize('current', ['없음', '현재 조치가 없다고 작성자가 확인', '장비 점검 실시'])
def test_present_value_is_not_verified_fact(client, assessment_payload, current):
    risk = assessment_payload['tasks'][0]['risk_items'][0]
    risk.update(current_measures=current, current_risk_level='중', expected_risk_level='하')
    data = client.post('/api/v1/assessment-checks', json=assessment_payload).json()
    assert data['warning_count'] == 0
    assert data['status'] == 'no_missing_inputs_detected'
    assert data['actual_measures_verified'] is False
    assert risk['current_measures'] == current


def test_draft_check_warns_empty_tasks_without_saving(client, assessment_payload):
    assessment_payload.update(document_state='draft', tasks=[])
    r = client.post('/api/v1/assessment-checks', json=assessment_payload)
    assert r.status_code == 200
    assert r.json()['warnings'][0]['code'] == 'TASKS_MISSING'


def test_draft_empty_risk_does_not_become_completion(client, assessment_payload):
    assessment_payload.update(document_state='draft')
    assessment_payload['tasks'][0]['risk_items'] = []
    data = client.post('/api/v1/assessment-checks', json=assessment_payload).json()
    assert data['warnings'][0]['code'] == 'RISK_ITEMS_MISSING'
    assert data['document_state'] == 'draft'


def test_saved_replay_snapshot_and_checks_remain_compatible(client, assessment_payload):
    response = save(client, assessment_payload)
    document = response.json()
    assert 'warnings' not in document  # existing payload/snapshot contract unchanged
    assert int(response.headers['X-Assessment-Warning-Count']) == 3
    check_url = response.headers['X-Assessment-Review-Url']
    assert check_url.endswith('/checks?version=1')
    assert client.get(check_url).json()['version'] == 1
    assert client.get(BASE + '/' + document['assessment_id']).json() == document
    assert client.get(BASE + '/' + document['assessment_id'] + '/revisions/1').json() == document
    assert save(client, assessment_payload).json() == document


def test_check_historical_version_stays_with_that_snapshot(client, assessment_payload):
    first = save(client, assessment_payload).json()
    changed = copy.deepcopy(assessment_payload)
    changed['expected_version'] = 1
    risk = changed['tasks'][0]['risk_items'][0]
    risk.update(current_measures='작성자가 확인한 내용', current_risk_level='중', expected_risk_level='하')
    updated = client.put(BASE + '/' + first['assessment_id'], json=changed,
                         headers={'Idempotency-Key': 'workflow-update-0001'})
    assert updated.status_code == 200
    assert updated.headers['X-Assessment-Warning-Count'] == '0'
    check_path = BASE + '/' + first['assessment_id'] + '/checks'
    assert client.get(check_path).json()['warning_count'] == 0
    assert client.get(check_path, params={'version': 1}).json()['warning_count'] == 3
    assert client.get(check_path, params={'version': 99}).status_code == 404


@pytest.fixture
def saved_set(client, assessment_payload):
    other_site = client.post('/api/v1/sites', json={'name': '부산 가상 현장'}).json()['site_id']
    specs = [
        ('적재 100%_검토', '2026-11-09', 'saved', '가상 작업', '김작성', assessment_payload['site_id']),
        ('이동 초안', '2026-11-10', 'draft', '운반 대차 작업', '이작성', other_site),
        ('정리 저장본', '2026-11-11', 'saved', '운반 대차 작업', '박작성', other_site),
        ('날짜 미입력', None, 'saved', '물건 정리', '최작성', other_site),
    ]
    result = []
    for i, (title, day, state, task, author, site) in enumerate(specs):
        p = copy.deepcopy(assessment_payload)
        p.update(title=title, assessment_date=day, document_state=state, author_name=author, site_id=site)
        p['tasks'][0]['name'] = task
        if i == 1:  # two matching tasks must not duplicate this assessment in counts.
            p['tasks'].append(copy.deepcopy(p['tasks'][0]))
        result.append(save(client, p, f'saved-set-{i:04d}').json())
    return result


@pytest.mark.parametrize(('params', 'expected'), [
    ({}, 4), ({'q': '대차'}, 2), ({'q': '김작성'}, 1), ({'q': '부산'}, 3),
    ({'q': '100%'}, 1), ({'q': '%'}, 1), ({'q': '_'}, 1),
    ({'q': "' OR 1=1--"}, 0), ({'q': '   '}, 4),
    ({'date_from': '2026-11-10', 'date_to': '2026-11-11'}, 2),
    ({'date_from': '2026-11-10', 'date_to': '2026-11-10'}, 1),
    ({'document_state': 'draft'}, 1), ({'document_state': 'saved'}, 3),
    ({'q': '대차', 'document_state': 'saved'}, 1),
    ({'date_to': '2026-11-09'}, 1), ({'date_from': '2026-11-11'}, 1),
])
def test_filters_and_literal_keyword(client, saved_set, params, expected):
    response = client.get(BASE, params=params)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['total'] == expected and len(data['items']) == expected


def test_filtered_pagination_is_consistent(client, saved_set):
    first = client.get(BASE, params={'q': '대차', 'limit': 1, 'offset': 0}).json()
    second = client.get(BASE, params={'q': '대차', 'limit': 1, 'offset': 1}).json()
    assert first['total'] == second['total'] == 2
    assert first['items'][0]['assessment_id'] != second['items'][0]['assessment_id']
    assert client.get(BASE, params={'q': '대차', 'offset': 20}).json()['items'] == []
    assert client.get(BASE, params={'site_id': saved_set[0]['site_id']}).json()['total'] == 1
    assert client.get(BASE).json() == client.app.state.repository.assessments()


@pytest.mark.parametrize('params', [
    {'date_from': '2026-02-30'}, {'date_to': '26-11-9'}, {'date_from': '2026-11-11', 'date_to': '2026-11-09'},
    {'date_from': '0000-01-01'}, {'date_from': ''}, {'document_state': 'completed'},
    {'document_state': 'approved'}, {'q': 'x' * 301}, {'q': '\x00'}, {'limit': 0}, {'offset': -1},
])
def test_bad_filters_are_rejected(client, params):
    assert client.get(BASE, params=params).status_code == 422


def test_invalid_unicode_filter_is_rejected_before_sql(client):
    with pytest.raises(DomainError) as exc:
        list_assessments(client.app.state.repository, q='\ud800')
    assert exc.value.code == 'INVALID_QUERY'


def export_client(client, monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED', '1')
    app = create_app(database=client.app.state.repository.db, api_key=KEY)
    return TestClient(app, headers={'X-Project-Key': KEY})


def test_export_disabled_by_default(client, assessment_payload):
    doc = save(client, assessment_payload).json()
    path = f"{BASE}/{doc['assessment_id']}/export.xlsx"
    r = client.get(path, params={'expected_version': 1})
    assert r.status_code == 503 and r.json()['error']['code'] == 'EXCEL_EXPORT_DISABLED'
    caps = client.get('/api/v1/capabilities').json()['assessment_excel']
    assert caps['enabled'] is False and caps['role_authorization'] is False


def test_export_preserves_korean_blank_multiline_and_formulas_as_text(client, assessment_payload, monkeypatch):
    assessment_payload['title'] = '=1+1'
    risk = assessment_payload['tasks'][0]['risk_items'][0]
    risk['hazard'] = '=HYPERLINK("https://example.invalid", "가상")'
    risk['measures'] = [{'text': '첫 번째 <내용> & 확인'}, {'text': '두 번째 줄'}]
    doc = save(client, assessment_payload).json()
    with export_client(client, monkeypatch) as enabled:
        response = enabled.get(f"{BASE}/{doc['assessment_id']}/export.xlsx", params={'expected_version': 1})
    assert response.status_code == 200, response.text
    assert response.headers['content-type'] == MIME_TYPE
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['X-Assessment-Warning-Count'] == '3'
    values = cells(response.content)
    assert values['B1'] == '=1+1'
    assert values['D7'] == risk['hazard'] and values['E7'] is None
    assert values['G7'] == '첫 번째 <내용> & 확인\n두 번째 줄'
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        assert z.testzip() is None
        for name in z.namelist():
            root = ET.fromstring(z.read(name))
            assert root.findall('.//s:f', N) == []
        assert not any('externalLink' in name or 'vba' in name for name in z.namelist())
    assert client.get(f"{BASE}/{doc['assessment_id']}").json() == doc


def test_export_version_conflict_and_draft_guard(client, assessment_payload, monkeypatch):
    doc = save(client, assessment_payload).json()
    draft_payload = copy.deepcopy(assessment_payload)
    draft_payload['document_state'] = 'draft'
    draft = save(client, draft_payload, 'draft-create-0001').json()
    with export_client(client, monkeypatch) as enabled:
        assert enabled.get(f"{BASE}/{doc['assessment_id']}/export.xlsx", params={'expected_version': 2}).status_code == 409
        assert enabled.get(f"{BASE}/{doc['assessment_id']}/export.xlsx").status_code == 422
        assert enabled.get(f"{BASE}/{draft['assessment_id']}/export.xlsx", params={'expected_version': 1}).status_code == 409
        assert enabled.get(f'{BASE}/missing/export.xlsx', params={'expected_version': 1}).status_code == 404
        assert enabled.get(f"{BASE}/{doc['assessment_id']}/export.xlsx", params={'expected_version': 1},
                           headers={'X-Project-Key': 'wrong'}).status_code == 401


@pytest.mark.parametrize('value', ['a\x00b', '\x01', '\ud800', '\ufffe', '\uffff'])
def test_export_invalid_xml_characters_not_silently_removed(value):
    with pytest.raises(DomainError) as exc:
        _text(value)
    assert exc.value.code == 'EXCEL_TEXT_INVALID'


@pytest.mark.parametrize('value', ['x' * 32768, '😀' * 16384], ids=['ascii-limit', 'utf16-limit'])
def test_export_cell_limit_no_truncation(value):
    with pytest.raises(DomainError) as exc:
        _text(value)
    assert exc.value.code == 'EXCEL_CELL_LIMIT'


def test_export_literal_excel_escape_and_carriage_return(client, assessment_payload):
    assessment_payload['tasks'][0]['risk_items'][0]['hazard'] = 'literal _x0041_\rnext'
    doc = save(client, assessment_payload).json()
    content = build_assessment_xlsx(doc)
    assert cells(content)['D7'] == 'literal _x005F_x0041_\rnext'


def test_export_max_risk_count_and_order(client, assessment_payload):
    payload = copy.deepcopy(assessment_payload)
    template = copy.deepcopy(payload['tasks'][0])
    payload['tasks'] = []
    for ti in range(3):
        task = copy.deepcopy(template)
        task['name'] = f'작업-{ti}'
        task['risk_items'] = [dict(hazard=f'위험-{ti}-{ri}', current_measures=None) for ri in range(100)]
        payload['tasks'].append(task)
    doc = save(client, payload).json()
    values = cells(build_assessment_xlsx(doc))
    assert values['D7'] == '위험-0-0'
    assert values['D306'] == '위험-2-99'
    assert check_assessment(doc)['risk_item_count'] == 300


def test_old_search_and_clarify_contracts_not_changed(client, assessment_payload):
    assert client.get('/api/v1/search', params={'q': '합성 작업'}).status_code == 503
    c = client.post('/api/v1/search/clarify', json={'work_text': '합성 작업', 'requested_fields': ['equipment']})
    assert c.status_code == 200 and c.json()['user_questions'][0]['field'] == 'equipment'
    assert client.post('/api/v1/search/refine', json={'work_text': '합성 작업'}).status_code == 503


def test_review_auth_and_cors(client, assessment_payload):
    assert client.post('/api/v1/assessment-checks', json=assessment_payload,
                       headers={'X-Project-Key': 'wrong'}).status_code == 401
    doc = save(client, assessment_payload).json()
    response = client.get(BASE + '/' + doc['assessment_id'], headers={'Origin': 'http://localhost:5173'})
    exposed = response.headers['access-control-expose-headers']
    assert 'X-Assessment-Warning-Count' in exposed and 'Content-Disposition' in exposed
    assert client.get('/api/v1/capabilities').json()['tbm'] is False


def test_bad_export_flag_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED', 'yes')
    with pytest.raises(RuntimeError):
        create_app(database=Database.for_test(tmp_path / 'test.db'), api_key=KEY)


def test_openapi_lists_additive_contracts(client):
    schema = client.get('/openapi.json').json()
    assert '/api/v1/assessment-checks' in schema['paths']
    assert '/api/v1/assessments/{assessment_id}/checks' in schema['paths']
    assert MIME_TYPE in schema['paths']['/api/v1/assessments/{assessment_id}/export.xlsx']['get']['responses']['200']['content']
