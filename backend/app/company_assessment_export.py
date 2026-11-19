"""Map saved values to the selected 2.위험성평가표(양식).xlsx layout.

Only blank-form styling and headings are read from the bundled template. Source
workbook metadata, printer settings, links and approval values are never copied.
The existing detail sheet retains fields that do not occur in the company form.
"""
from copy import deepcopy
import io
from pathlib import Path
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

from .assessment_export import NS, REL_NS, _column, _text, _xml, _write_package_part
from .measure_tracking import measure_text

TEMPLATE_PATH = Path(__file__).with_name('templates') / 'assessment-company-form-v1.xlsx'
TEMPLATE_SHA256 = '400ea19eb4fde8b223b1ef8c4c6b6d786a520043dde25b9caeca4b49ca30b379'
FORM_SHEET = '위험성평가표'
N = {'s': NS}
WIDTHS = [11.140625, 30.28515625, 32.5703125, 8, 7.28515625, 7.28515625,
          40.140625, 13, 13, 13, 13, 13]
MAX_LINES = 22


def _q(name):
    return '{' + NS + '}' + name


def _package_xml(root, namespace):
    # OPC readers require the package vocabulary's default namespace on these
    # parts. Do not use ElementTree's process-global namespace registration.
    root = deepcopy(root)
    for element in root.iter():
        element.tag = element.tag.removeprefix('{' + namespace + '}')
    root.set('xmlns', namespace)
    return _xml(root)


def _chunks(value, width):
    """Split only at display-row boundaries, preserving every source character."""
    value = '' if value is None else str(value)
    _text(value)  # Apply the same Unicode/cell-length validation as detail export.
    if not value:
        return [('', 1)]
    capacity = max(1, int(width - 2))
    parts, start, used, lines = [], 0, 0, 1
    for i, char in enumerate(value):
        units = 2 if unicodedata.east_asian_width(char) in ('W', 'F') else 1
        next_line = char == '\n' or (char != '\r' and used + units > capacity)
        if next_line:
            if lines == MAX_LINES:
                # A newline belongs to the preceding segment; soft-wrap chars
                # belong to the next one. Neither is discarded or duplicated.
                end = i + 1 if char == '\n' else i
                parts.append((value[start:end], lines))
                start, lines, used = end, 1, 0
                if char == '\n':
                    continue
            else:
                lines += 1
                used = 0
        if char not in '\r\n':
            used += units
    if start < len(value):
        parts.append((value[start:], lines))
    return parts or [('', 1)]


def _cell(row, column, value, style):
    cell = ET.SubElement(row, _q('c'), r=f'{_column(column)}{row.get("r")}', s=str(style))
    text = _text(value)
    if text not in (None, ''):
        cell.set('t', 'inlineStr')
        inline = ET.SubElement(cell, _q('is'))
        ET.SubElement(inline, _q('t'), {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'}).text = text


def _merge_styles(review, template):
    """Append template styles without renumbering existing detail-sheet styles."""
    target, source = ET.fromstring(review), ET.fromstring(template)
    offsets = {name: len(target.find(_q(name))) for name in
               ('fonts', 'fills', 'borders', 'cellStyleXfs', 'cellXfs')}
    num_formats = source.find(_q('numFmts'))
    if num_formats is not None:
        target.insert(0, deepcopy(num_formats))
    for name in ('fonts', 'fills', 'borders', 'cellStyleXfs', 'cellXfs'):
        dest = target.find(_q(name))
        for index, original in enumerate(source.find(_q(name))):
            child = deepcopy(original)
            if name in ('cellStyleXfs', 'cellXfs'):
                for attr, section in [('fontId', 'fonts'), ('fillId', 'fills'), ('borderId', 'borders')]:
                    child.set(attr, str(int(child.get(attr, '0')) + offsets[section]))
                if child.get('xfId') is not None:
                    child.set('xfId', str(int(child.get('xfId')) + offsets['cellStyleXfs']))
                if name == 'cellXfs':
                    alignment = child.find(_q('alignment'))
                    if alignment is None:
                        alignment = ET.SubElement(child, _q('alignment'))
                    alignment.set('wrapText', '1')
                    if index in (29, 30):
                        alignment.set('horizontal', 'center')
            dest.append(child)
        dest.set('count', str(len(dest)))
    colors = source.find(_q('colors'))
    if colors is not None:
        target.append(deepcopy(colors))
    return _xml(target), offsets['cellXfs']


def _form(document, source, strings, style_offset):
    root = ET.Element(_q('worksheet'))
    props = ET.SubElement(root, _q('sheetPr'))
    ET.SubElement(props, _q('pageSetUpPr'), fitToPage='1')
    views = ET.SubElement(root, _q('sheetViews'))
    view = ET.SubElement(views, _q('sheetView'), workbookViewId='0', showGridLines='0')
    ET.SubElement(view, _q('pane'), ySplit='6', topLeftCell='A7', activePane='bottomLeft', state='frozen')
    cols = deepcopy(source.find(_q('cols')))
    root.append(cols)
    data = ET.SubElement(root, _q('sheetData'))
    tasks = document.get('tasks', [])
    task_title = tasks[0]['name'] if len(tasks) == 1 else f'공정별 아래 표 참조 (총 {len(tasks)}개 작업)'
    replacements = {'A3': '■ 사업장명 :  ' + (document.get('site_name') or ''),
                    'A4': '■ 작업공정명 :  ' + task_title,
                    'I4': document.get('assessment_date') or ''}
    for original in source.findall('s:sheetData/s:row', N):
        number = int(original.get('r'))
        if number > 6:
            break
        row = ET.SubElement(data, _q('row'), r=str(number), ht=original.get('ht', '18'), customHeight='1')
        for original_cell in original.findall('s:c', N):
            address = original_cell.get('r')
            letters = ''.join(c for c in address if c.isalpha())
            column = 0
            for c in letters:
                column = column * 26 + ord(c) - ord('A') + 1
            if column > 12:
                continue
            value = original_cell.findtext('s:v', namespaces=N)
            if original_cell.get('t') == 's':
                value = strings[int(value)]
            value = replacements.get(address, value)
            # Signature boxes stay blank; a saved author name is not a signature.
            if address in ('K2', 'L2'):
                value = None
            _cell(row, column, value, int(original_cell.get('s', '0')) + style_offset)
        if number == 3:
            row.set('ht', str(max(18.75, 15 * (1 + len(replacements['A3']) // 75))))
        if number == 4:
            lines = sum(n for _, n in _chunks(replacements['A4'], WIDTHS[0] + WIDTHS[1]))
            row.set('ht', str(max(31.5, 12 * lines + 8)))
    body_styles = [int(c.get('s', '0')) + style_offset for c in
                   source.findall("s:sheetData/s:row[@r='7']/s:c", N)][:12]
    rows = []
    for task in tasks:
        for risk in task.get('risk_items', []):
            level = (risk.get('current_risk_level') or '').strip()
            values = [task['name'], risk['hazard'], risk.get('current_measures'),
                      '●' if level == '상' else None, '●' if level == '중' else None,
                      '●' if level == '하' else None,
                      '\n'.join(measure_text(m) for m in risk.get('measures', [])),
                      risk.get('due_date'), None, risk.get('assignee_name'),
                      risk.get('completed_date'), None]
            segments = [_chunks(value, WIDTHS[i]) for i, value in enumerate(values)]
            for part in range(max(map(len, segments))):
                cells = [segments[i][part] if part < len(segments[i]) else ('', 1) for i in range(12)]
                if part and not cells[0][0]:
                    cells[0] = ('↳ 위 작업 계속', 2)
                rows.append(cells)
    while len(rows) < 6:
        rows.append([('', 1)] * 12)
    for number, values in enumerate(rows, 7):
        height = max(70.5, 13 * max(lines for _, lines in values) + 10)
        row = ET.SubElement(data, _q('row'), r=str(number), ht=str(height), customHeight='1')
        for column, (value, _) in enumerate(values, 1):
            _cell(row, column, value, body_styles[column - 1])
    merges = deepcopy(source.find(_q('mergeCells')))
    # The original label spills over empty cells. Merge that same visual space
    # so a long saved site name can wrap without covering the next field.
    ET.SubElement(merges, _q('mergeCell'), ref='A3:L3')
    merges.set('count', str(len(merges)))
    root.append(merges)
    root.append(deepcopy(source.find(_q('pageMargins'))))
    ET.SubElement(root, _q('pageSetup'), paperSize='9', orientation='landscape', fitToWidth='1', fitToHeight='0')
    footer = ET.SubElement(root, _q('headerFooter'))
    identifier = str(document['assessment_id']).replace('&', '&&')
    ET.SubElement(footer, _q('oddFooter')).text = (
        f'&L문서 {identifier} / v{document["version"]} · 상세/원문: 평가표 시트'
        '&R&P / &N')
    return _xml(root), len(rows) + 6


def add_company_form(document, review_bytes):
    with zipfile.ZipFile(io.BytesIO(review_bytes)) as original:
        parts = {name: original.read(name) for name in original.namelist()}
    with zipfile.ZipFile(TEMPLATE_PATH) as source:
        strings = [''.join(x.itertext()) for x in ET.fromstring(source.read('xl/sharedStrings.xml'))]
        parts['xl/styles.xml'], offset = _merge_styles(parts['xl/styles.xml'], source.read('xl/styles.xml'))
        parts['xl/worksheets/sheet3.xml'], last = _form(
            document, ET.fromstring(source.read('xl/worksheets/sheet1.xml')), strings, offset)
        parts['xl/theme/theme1.xml'] = source.read('xl/theme/theme1.xml')
    book = ET.fromstring(parts['xl/workbook.xml'])
    sheets = book.find(_q('sheets'))
    sheets.insert(0, ET.Element(_q('sheet'), name=FORM_SHEET, sheetId='3', attrib={'{' + REL_NS + '}id': 'rId4'}))
    names = ET.SubElement(book, _q('definedNames'))
    ET.SubElement(names, _q('definedName'), name='_xlnm.Print_Area', localSheetId='0').text = f"'{FORM_SHEET}'!$A$1:$L${last}"
    ET.SubElement(names, _q('definedName'), name='_xlnm.Print_Titles', localSheetId='0').text = f"'{FORM_SHEET}'!$1:$6"
    parts['xl/workbook.xml'] = _xml(book)
    rels = ET.fromstring(parts['xl/_rels/workbook.xml.rels'])
    rel_ns = 'http://schemas.openxmlformats.org/package/2006/relationships'
    for rid, kind, target in [('rId4', 'worksheet', 'worksheets/sheet3.xml'), ('rId5', 'theme', 'theme/theme1.xml')]:
        ET.SubElement(rels, '{' + rel_ns + '}Relationship', Id=rid, Type=REL_NS + '/' + kind, Target=target)
    parts['xl/_rels/workbook.xml.rels'] = _package_xml(rels, rel_ns)
    types = ET.fromstring(parts['[Content_Types].xml'])
    content_ns = 'http://schemas.openxmlformats.org/package/2006/content-types'
    for part, suffix in [('/xl/worksheets/sheet3.xml', 'spreadsheetml.worksheet+xml'),
                         ('/xl/theme/theme1.xml', 'theme+xml')]:
        ET.SubElement(types, '{' + content_ns + '}Override', PartName=part,
                      ContentType='application/vnd.openxmlformats-officedocument.' + suffix)
    parts['[Content_Types].xml'] = _package_xml(types, content_ns)
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as result:
        for name, content in parts.items():
            _write_package_part(result, name, content)
    return output.getvalue()
