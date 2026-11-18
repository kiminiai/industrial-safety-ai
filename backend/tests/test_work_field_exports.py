"""Work fields must stay in their own columns across save/edit/version/export."""
import copy
import csv
import io

import openpyxl
import pytest

from test_multi_risk_editing import edit_payload


@pytest.fixture(autouse=True)
def exports_enabled(monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED', '1')
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED', '1')


def test_distinct_work_fields_survive_multitask_edit_and_both_exports(client, assessment_payload):
    payload = copy.deepcopy(assessment_payload)
    first = payload['tasks'][0]
    first.update(name='입고 운반', description='대차로 상자를 옮깁니다.\n두 번 왕복합니다.',
                 conditions='비가 옵니다.\n외부 통로 바닥이 젖었습니다.')
    second = copy.deepcopy(first)
    second.update(name='창고 내부 정리', description='작업대에 상자를 분류합니다.', conditions='실내, 바닥 건조')
    second['risk_items'] = [copy.deepcopy(first['risk_items'][0])]
    payload['tasks'].append(second)
    saved = client.post('/api/v1/assessments', json=payload,
                        headers={'Idempotency-Key': 'work-field-create'})
    assert saved.status_code == 201, saved.text
    v1 = saved.json()
    route = '/api/v1/assessments/' + v1['assessment_id']
    update = edit_payload(v1)
    update['tasks'][0]['conditions'] = '비가 그쳤습니다.\n외부 바닥 물기는 남았습니다.'
    edited = client.put(route, json=update, headers={'Idempotency-Key': 'work-field-edit'})
    assert edited.status_code == 200, edited.text
    v2 = edited.json()
    assert v2['version'] == 2
    assert client.get(route).json() == v2
    assert client.get(route + '/revisions/1').json() == v1
    for original, latest in zip(v1['tasks'], v2['tasks']):
        assert (original['name'], original['description']) == (latest['name'], latest['description'])
    assert v2['tasks'][1]['conditions'] == '실내, 바닥 건조'

    def check_exports(document):
        expected = [(task['name'], task['description'], task['conditions'])
                    for task in document['tasks'] for _ in task['risk_items']]
        raw = client.get(route + '/export.xlsx', params={'expected_version': document['version']})
        assert raw.status_code == 200, raw.text
        book = openpyxl.load_workbook(io.BytesIO(raw.content), read_only=True, data_only=True)
        try:
            rows = list(book['평가표'].values)
            assert rows[5][:3] == ('작업명', '작업 내용', '작업 조건')
            assert [tuple(row[:3]) for row in rows[6:]] == expected
        finally:
            book.close()
        raw = client.get(route + '/export.csv', params={'expected_version': document['version']})
        assert raw.status_code == 200, raw.text
        rows = list(csv.DictReader(io.StringIO(raw.content.decode('utf-8-sig'), newline='')))
        assert [(r['작업명'], r['작업 내용'], r['작업 조건']) for r in rows] == expected

    check_exports(v2)
    assert client.get(route).json() == v2  # Export cannot rewrite the saved fields.
    assert client.get(route + '/revisions/1').json() == v1
