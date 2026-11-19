"""Selected form mapping, printable overflow, saved-version and data boundaries."""
import copy
import hashlib
import io
import zipfile

import openpyxl
import pytest

from app.assessment_export import build_assessment_xlsx, TEMPLATE_VERSION
from app.company_assessment_export import TEMPLATE_PATH, TEMPLATE_SHA256, FORM_SHEET, _chunks
from test_multi_risk_editing import edit_payload


def save(client, payload):
    response = client.post('/api/v1/assessments', json=payload,
                           headers={'Idempotency-Key': 'company-form-create'})
    assert response.status_code == 201, response.text
    return response.json()


def workbook(document):
    return openpyxl.load_workbook(io.BytesIO(build_assessment_xlsx(document)))


def test_selected_template_layout_and_saved_field_mapping(client, assessment_payload):
    payload = copy.deepcopy(assessment_payload)
    payload.update(assessment_date='2026-11-19', author_name='작성자이지 서명자가 아님')
    task = payload['tasks'][0]
    task.update(name='합성 운반 작업', description='상자 운반', conditions='외부 통로')
    risk = task['risk_items'][0]
    risk.update(hazard='대차 접촉\n통로 혼재', current_measures='현재 조치\n둘째 줄',
                current_risk_level='중', expected_risk_level='하', due_date='2026-11-20',
                completed_date='2026-11-21', assignee_name='합성 담당', assignee_department='합성 부서',
                measures=[{'text': '검토한 추가 대책'}])
    doc = save(client, payload)
    original = copy.deepcopy(doc)
    assert hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest() == TEMPLATE_SHA256
    book = workbook(doc)
    try:
        assert book.sheetnames == [FORM_SHEET, '평가표', '입력확인']
        assert book.active.title == FORM_SHEET
        sheet = book[FORM_SHEET]
        assert sheet['C4'].value == '위험성평가표'
        assert sheet['A3'].value == '■ 사업장명 :  ' + doc['site_name']
        assert sheet['A4'].value.endswith(task['name'])
        assert sheet['I4'].value == '2026-11-19'
        assert [sheet.cell(7, c).value for c in range(1, 13)] == [
            '합성 운반 작업', '대차 접촉\n통로 혼재', '현재 조치\n둘째 줄',
            None, '●', None, '검토한 추가 대책', '2026-11-20', None, '합성 담당', '2026-11-21', None]
        assert sheet['K2'].value is sheet['L2'].value is None
        assert str(sheet.print_area) == "'위험성평가표'!$A$1:$L$12"
        assert sheet.print_title_rows == '$1:$6'
        assert sheet.page_setup.orientation == 'landscape'
        assert sheet.page_setup.fitToWidth == 1 and sheet.page_setup.fitToHeight == 0
        assert {'D5:F5', 'A5:A6', 'L5:L6', 'A3:L3'} <= {str(x) for x in sheet.merged_cells.ranges}
        assert sheet.column_dimensions['B'].width == 30.28515625
        assert sheet['C4'].font.sz == 20
        # Detail sheet retains work conditions, expected grade, department and source ID.
        assert book['평가표']['B7'].value == '상자 운반'
        assert book['평가표']['C7'].value == '외부 통로'
        assert book['평가표']['H7'].value == '하'
        assert book['평가표']['J7'].value == '합성 부서'
    finally:
        book.close()
    assert doc == original
    assert client.get('/api/v1/assessments/' + doc['assessment_id']).json() == doc


@pytest.mark.parametrize('level,marked', [('상','D'), ('중','E'), ('하','F'), (None,None), ('높음(5)',None)])
def test_risk_grade_is_not_inferred_and_unknown_value_is_retained(client, assessment_payload, level, marked):
    assessment_payload['tasks'][0]['risk_items'][0]['current_risk_level'] = level
    book = workbook(save(client, assessment_payload))
    try:
        sheet = book[FORM_SHEET]
        assert [c for c in ('D','E','F') if sheet[c+'7'].value == '●'] == ([marked] if marked else [])
        assert book['평가표']['F7'].value == level
        assert sheet['I7'].value is sheet['L7'].value is None
    finally:
        book.close()


def test_many_risks_preserve_order_and_extend_print_area(client, assessment_payload):
    task = assessment_payload['tasks'][0]
    task['risk_items'] = [{'hazard': f'위험 {i}'} for i in range(100)]
    assessment_payload['tasks'] = [copy.deepcopy(task) for _ in range(3)]
    book = workbook(save(client, assessment_payload))
    try:
        sheet = book[FORM_SHEET]
        assert sheet.max_row == 306
        assert [sheet.cell(i, 2).value for i in range(7, 307)] == [f'위험 {i}' for _ in range(3) for i in range(100)]
        assert '$L$306' in str(sheet.print_area)
        assert sheet['A4'].value.endswith('(총 3개 작업)')
    finally:
        book.close()


@pytest.mark.parametrize('value', ['한글 긴 내용 '*900, '행\n'*600, '가😀\r\n'*500])
def test_long_text_splits_into_printable_continuations_without_loss(client, assessment_payload, value):
    assessment_payload['tasks'][0]['risk_items'][0]['hazard'] = value
    doc = save(client, assessment_payload)
    saved = doc['tasks'][0]['risk_items'][0]['hazard']
    book = workbook(doc)
    try:
        sheet = book[FORM_SHEET]
        assert ''.join(sheet.cell(i, 2).value or '' for i in range(7, sheet.max_row + 1)) == saved
        assert all(row.height <= 296 for i, row in sheet.row_dimensions.items() if i >= 7)
        assert any(sheet.cell(i, 1).value == '↳ 위 작업 계속' for i in range(8, sheet.max_row + 1))
        assert book['평가표']['D7'].value == saved
    finally:
        book.close()


def test_formula_like_text_remains_literal_and_output_has_no_source_metadata(client, assessment_payload):
    assessment_payload['tasks'][0]['risk_items'][0]['hazard'] = '=HYPERLINK("https://invalid.example", "한글")'
    content = build_assessment_xlsx(save(client, assessment_payload))
    book = openpyxl.load_workbook(io.BytesIO(content))
    try:
        assert book[FORM_SHEET]['B7'].data_type == 's'
        assert book[FORM_SHEET]['B7'].value.startswith('=HYPERLINK')
    finally:
        book.close()
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        assert not any(n.startswith(('docProps/', 'xl/printerSettings/', 'xl/externalLinks/')) for n in z.namelist())
        assert b'absPath' not in z.read('xl/workbook.xml')


def test_default_api_exports_updated_saved_version_and_rejects_stale_or_draft(client, assessment_payload, monkeypatch):
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED','1')
    from test_assessment_workflow import export_client
    first = save(client, assessment_payload)
    route = '/api/v1/assessments/' + first['assessment_id']
    changed = edit_payload(first)
    changed['tasks'][0]['risk_items'][0]['hazard'] = '수정 저장한 위험요인'
    second = client.put(route, json=changed, headers={'Idempotency-Key':'company-form-update'}).json()
    assert second['version'] == 2
    with export_client(client, monkeypatch) as enabled:
        response = enabled.get(route+'/export.xlsx',params={'expected_version':2})
        assert response.status_code == 200
        assert response.headers['X-Assessment-Template'] == TEMPLATE_VERSION
        assert enabled.get(route+'/export.xlsx',params={'expected_version':1}).status_code == 409
        book = openpyxl.load_workbook(io.BytesIO(response.content))
        try:
            assert book[FORM_SHEET]['B7'].value == '수정 저장한 위험요인'
        finally:
            book.close()
    assert client.get(route+'/revisions/1').json() == first
    assert client.get(route).json() == second


def test_chunk_boundaries_preserve_explicit_and_soft_wraps():
    for text in ['\n'*100, '가'*1000, 'a\r\nb'*100, '가\n'*22, 'x'*660+'\n']:
        pieces = _chunks(text, 10)
        assert ''.join(part for part, _ in pieces) == text
        assert max(lines for _, lines in pieces) <= 22


def test_saved_version_export_is_identical_across_download_dates(client, assessment_payload, monkeypatch):
    doc = save(client, assessment_payload)
    before = copy.deepcopy(doc)
    monkeypatch.setattr('zipfile.time.localtime', lambda: (2026, 11, 18, 12, 0, 0, 2, 322, -1))
    first = build_assessment_xlsx(doc)
    monkeypatch.setattr('zipfile.time.localtime', lambda: (2027, 1, 1, 23, 59, 58, 4, 1, -1))
    second = build_assessment_xlsx(doc)
    assert first == second
    assert doc == before
    with zipfile.ZipFile(io.BytesIO(second)) as package:
        assert all(part.date_time == (1980, 1, 1, 0, 0, 0) for part in package.infolist())
    book = openpyxl.load_workbook(io.BytesIO(second))
    try:
        assert book[FORM_SHEET]['B7'].value == doc['tasks'][0]['risk_items'][0]['hazard']
    finally:
        book.close()
    changed = copy.deepcopy(doc)
    changed['version'] += 1
    changed['tasks'][0]['risk_items'][0]['hazard'] = '수정된 합성 위험'
    assert build_assessment_xlsx(changed) != first
