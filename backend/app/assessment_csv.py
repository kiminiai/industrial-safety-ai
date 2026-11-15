"""CSV compatibility export of an explicit saved version; no inference or writes."""
import csv
import io
from .assessment_export import HEADERS, NOTICE
from .errors import DomainError
from .measure_tracking import measure_text

MIME_TYPE = 'text/csv'


def safe_cell(value):
    value = '' if value is None else str(value)
    # Quoting alone does not stop spreadsheet formula execution.
    probe = value.lstrip(' \t\r\n\ufeff')
    if probe.startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')):
        return "'" + value
    return value


def build_assessment_csv(document):
    if document.get('document_state') != 'saved':
        raise DomainError('EXPORT_REQUIRES_SAVED_DOCUMENT', '작성중 문서는 먼저 저장본으로 저장해 주세요.', 409)
    metadata = ['문서 ID', '버전', '현장', '평가일', '작성자', '제목', '안내']
    output = io.StringIO(newline='')
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    writer.writerow(metadata + HEADERS)
    prefix = [document['assessment_id'], document['version'], document.get('site_name'),
              document.get('assessment_date'), document.get('author_name'), document['title'], NOTICE]
    for task in document.get('tasks', []):
        for risk in task.get('risk_items', []):
            values = [task['name'], task.get('description'), task.get('conditions'), risk['hazard'],
                      risk.get('current_measures'), risk.get('current_risk_level'),
                      '\n'.join(measure_text(m) for m in risk.get('measures', [])), risk.get('expected_risk_level'),
                      risk.get('assignee_name'), risk.get('assignee_department'), risk.get('due_date'),
                      risk.get('completed_date'), risk.get('catalog_id')]
            writer.writerow([safe_cell(v) for v in prefix + values])
    return output.getvalue().encode('utf-8-sig')
