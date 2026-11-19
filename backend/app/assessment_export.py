"""Saved assessment export using the user-selected company sample form.

All input is stored as inline text, never formulas, macros or external links.
The development endpoint is disabled by default pending form/role agreement.
"""
import io
import re
import math
import unicodedata
import zipfile
from xml.etree.ElementTree import Element, SubElement, tostring
from .assessment_checks import check_assessment
from .errors import DomainError
from .measure_tracking import measure_text

MIME_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TEMPLATE_VERSION = 'assessment-company-form-v1'
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NOTICE = '작성 검토본입니다. 저장·파일 출력은 제출·승인·현장 조치 완료·법적 적합성 확인이 아닙니다.'
HEADERS = ['작업명', '작업 내용', '작업 조건', '유해·위험요인', '현재 안전조치',
           '현재 위험성 수준', '개선대책', '개선 후 위험성 수준', '담당자', '담당부서',
           '개선 예정일', '완료일(사용자 입력)', '참고 항목 ID']


def _text(value):
    if value is None:
        return None
    value = str(value)
    # Excel counts UTF-16 code units, not Python code points.
    try:
        length = len(value.encode('utf-16-le')) // 2
    except UnicodeError as exc:
        raise DomainError('EXCEL_TEXT_INVALID', '출력할 문자의 형식을 확인하세요.', 422) from exc
    if length > 32767:
        raise DomainError('EXCEL_CELL_LIMIT', '한 셀의 내용이 Excel 제한을 초과합니다. 내용을 분리해 주세요.', 422)
    if any(ord(ch) < 32 and ch not in '\t\n\r' or ord(ch) in (0xFFFE, 0xFFFF) for ch in value):
        raise DomainError('EXCEL_TEXT_INVALID', '출력할 내용에 지원하지 않는 제어문자가 있습니다.', 422)
    # Escape literal Excel reserved sequences without changing the displayed text.
    return re.sub(r'_x[0-9A-Fa-f]{4}_', lambda m: '_x005F_' + m.group(0)[1:], value)


def _column(index):
    result = ''
    while index:
        index, rem = divmod(index - 1, 26)
        result = chr(65 + rem) + result
    return result


def _xml(root):
    return tostring(root, encoding='utf-8', xml_declaration=True).replace(b'\r', b'&#13;')


def _sheet(rows, widths, header_row, merges=()):
    root = Element('worksheet', xmlns=NS)
    props = SubElement(root, 'sheetPr')
    SubElement(props, 'pageSetUpPr', fitToPage='1')
    views = SubElement(root, 'sheetViews')
    view = SubElement(views, 'sheetView', workbookViewId='0')
    SubElement(view, 'pane', ySplit=str(header_row), topLeftCell=f'A{header_row + 1}',
               activePane='bottomLeft', state='frozen')
    cols = SubElement(root, 'cols')
    for index, width in enumerate(widths, 1):
        SubElement(cols, 'col', min=str(index), max=str(index), width=str(width), customWidth='1')
    data = SubElement(root, 'sheetData')
    for ri, values in enumerate(rows, 1):
        height = 32 if ri == header_row else 22
        for ci, value in enumerate(values):
            width = widths[min(ci, len(widths) - 1)]
            if (ri == 4 and header_row == 6) or (ri == 2 and header_row == 3):
                width = sum(widths)
            lines = sum(max(1, math.ceil(sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
                                           for ch in line) / max(width - 2, 1)))
                        for line in str(value or '').split('\n'))
            height = max(height, min(409, 15 * lines + 6))
        row = SubElement(data, 'row', r=str(ri), ht=str(height), customHeight='1')
        for ci, value in enumerate(values, 1):
            text = _text(value)
            cell = SubElement(row, 'c', r=f'{_column(ci)}{ri}', s='1' if ri == header_row else '2')
            if text is not None:
                cell.set('t', 'inlineStr')
                inline = SubElement(cell, 'is')
                SubElement(inline, 't', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'}).text = text
    if len(rows) > header_row:
        SubElement(root, 'autoFilter', ref=f'A{header_row}:{_column(len(widths))}{len(rows)}')
    if merges:
        merged = SubElement(root, 'mergeCells', count=str(len(merges)))
        for ref in merges:
            SubElement(merged, 'mergeCell', ref=ref)
    SubElement(root, 'pageMargins', left='0.25', right='0.25', top='0.5', bottom='0.5', header='0.2', footer='0.2')
    SubElement(root, 'pageSetup', orientation='landscape', paperSize='9', fitToWidth='1', fitToHeight='0')
    return _xml(root)


STYLES = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF8"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def build_assessment_xlsx(document: dict) -> bytes:
    """Render the selected form first, retaining the complete detail/check sheets."""
    from .company_assessment_export import add_company_form
    return add_company_form(document, _build_review_xlsx(document))


def _write_package_part(archive, name, content):
    """Keep packaging metadata independent of the download time and host OS."""
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 0
    info.external_attr = 0o600 << 16
    archive.writestr(info, content)


def _build_review_xlsx(document: dict) -> bytes:
    """Export one already-read saved snapshot without reads, writes or inference."""
    if document.get('document_state') != 'saved':
        raise DomainError('EXPORT_REQUIRES_SAVED_DOCUMENT', '작성중 문서는 먼저 저장본으로 저장해 주세요.', 409)
    checks = check_assessment(document)
    rows = [
        ['위험성평가 작성 검토본', document['title']],
        ['현장', document.get('site_name'), '평가일', document.get('assessment_date'),
         '작성자', document.get('author_name')],
        ['문서 ID', document['assessment_id'], '버전', document['version'], '출력 양식', TEMPLATE_VERSION],
        [NOTICE],
        ['입력 확인사항', checks['warning_count'], '세부 내용', '입력확인 시트를 확인하세요.'],
        HEADERS,
    ]
    for task in document.get('tasks', []):
        for risk in task.get('risk_items', []):
            rows.append([task['name'], task.get('description'), task.get('conditions'), risk['hazard'],
                         risk.get('current_measures'), risk.get('current_risk_level'),
                         '\n'.join(measure_text(m) for m in risk.get('measures', [])), risk.get('expected_risk_level'),
                         risk.get('assignee_name'), risk.get('assignee_department'), risk.get('due_date'),
                         risk.get('completed_date'), risk.get('catalog_id')])
    check_rows = [['문서 ID', document['assessment_id'], '버전', document['version']],
                  ['안내', checks['notice']], ['구분', '입력 위치', '확인 내용']]
    check_rows.extend([[w['code'], w['field'], w['message']] for w in checks['warnings']])
    if not checks['warnings']:
        check_rows.append(['누락 미탐지', '', '이 입력 검사에서 누락이 발견되지 않았습니다. 안전성 확인이 아닙니다.'])
    workbook = Element('workbook', {'xmlns': NS, 'xmlns:r': REL_NS})
    sheets = SubElement(workbook, 'sheets')
    for i, name in enumerate(('평가표', '입력확인'), 1):
        SubElement(sheets, 'sheet', name=name, sheetId=str(i), attrib={'r:id': f'rId{i}'})
    rels = Element('Relationships', xmlns='http://schemas.openxmlformats.org/package/2006/relationships')
    for i in (1, 2):
        SubElement(rels, 'Relationship', Id=f'rId{i}', Type=REL_NS + '/worksheet', Target=f'worksheets/sheet{i}.xml')
    SubElement(rels, 'Relationship', Id='rId3', Type=REL_NS + '/styles', Target='styles.xml')
    types = Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    for ext, content in [('rels', 'application/vnd.openxmlformats-package.relationships+xml'), ('xml', 'application/xml')]:
        SubElement(types, 'Default', Extension=ext, ContentType=content)
    for part, suffix in [('/xl/workbook.xml', 'sheet.main'), ('/xl/styles.xml', 'styles'),
                         ('/xl/worksheets/sheet1.xml', 'worksheet'), ('/xl/worksheets/sheet2.xml', 'worksheet')]:
        SubElement(types, 'Override', PartName=part, ContentType=f'application/vnd.openxmlformats-officedocument.spreadsheetml.{suffix}+xml')
    root_rels = Element('Relationships', xmlns='http://schemas.openxmlformats.org/package/2006/relationships')
    SubElement(root_rels, 'Relationship', Id='rId1', Type=REL_NS + '/officeDocument', Target='xl/workbook.xml')
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in {
            '[Content_Types].xml': _xml(types), '_rels/.rels': _xml(root_rels),
            'xl/workbook.xml': _xml(workbook), 'xl/_rels/workbook.xml.rels': _xml(rels),
            'xl/styles.xml': STYLES,
            'xl/worksheets/sheet1.xml': _sheet(rows, [22, 34, 26, 34, 34, 16, 38, 18, 15, 18, 15, 20, 28], 6, ('B1:M1', 'A4:M4', 'D5:M5')),
            'xl/worksheets/sheet2.xml': _sheet(check_rows, [34, 50, 80, 10], 3, ('B2:D2',)),
        }.items():
            _write_package_part(z, name, data)
    return output.getvalue()
