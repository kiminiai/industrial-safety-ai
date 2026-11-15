"""User-reported measures, versioned with the assessment; never inferred by AI.

The existing immutable assessment snapshot is authoritative for optional review
metadata. Existing relational text columns remain a compatible projection. No
DDL, automatic completion, grade assignment, or promotion to current controls.
"""
import copy
from .errors import DomainError

CONTRACT = 'assessment-measure-tracking-v1'
LABELS = {'unconfirmed': '이행 미확인', 'not_started': '미착수',
          'in_progress': '진행 중', 'implemented': '이행 완료(사용자 기록)'}


def request_document(payload):
    """Keep hashes for legacy idempotency keys byte-compatible with v0.2."""
    result = payload.model_dump(mode='json')
    for task in result['tasks']:
        for risk in task['risk_items']:
            if risk.get('current_measure_items') is None:
                risk.pop('current_measure_items', None)
            for measure in risk['measures']:
                if measure.get('implementation') is None:
                    measure.pop('implementation', None)
    return result


def prepared_payload(payload, old):
    """Preserve review data on unchanged legacy edits; require explicit list edits."""
    result = payload.model_copy(deep=True)
    prior = {r['risk_item_id']: r for t in (old or {}).get('tasks', []) for r in t['risk_items']}
    for task in result.tasks:
        for risk in task.risk_items:
            previous = prior.get(risk.risk_item_id, {})
            if risk.current_measure_items is None and 'current_measure_items' in previous:
                if risk.current_measures != previous.get('current_measures'):
                    raise DomainError('MEASURE_REVIEW_REQUIRED',
                        '현재 조치 목록이 있습니다. 최신 목록을 확인하고 current_measure_items로 수정해 주세요.', 409)
                risk.current_measure_items = copy.deepcopy(previous['current_measure_items'])
            if risk.current_measure_items is not None:
                risk.current_measures = '\n'.join(risk.current_measure_items)
            by_text = {}
            for m in previous.get('measures', []):
                by_text.setdefault(m['text'], []).append(m.get('implementation'))
            for measure in risk.measures:
                prior_values = by_text.get(measure.text, [])
                if measure.implementation is None and any(v is not None for v in prior_values):
                    if any(v != prior_values[0] for v in prior_values):
                        raise DomainError('MEASURE_REVIEW_REQUIRED',
                            '같은 문장의 이행 기록이 다릅니다. 대책별 이행 상태를 명시해 주세요.', 409)
                    from .models import MeasureImplementation
                    measure.implementation = MeasureImplementation.model_validate(prior_values[0])
    return result


def attach_submitted(document, payload):
    for saved_task, task in zip(document['tasks'], payload.tasks, strict=True):
        for saved, risk in zip(saved_task['risk_items'], task.risk_items, strict=True):
            if risk.current_measure_items is not None:
                saved['current_measure_items'] = list(risk.current_measure_items)
            for stored, measure in zip(saved['measures'], risk.measures, strict=True):
                if measure.implementation is not None:
                    stored['implementation'] = measure.implementation.model_dump(mode='json')
    return document


def attach_snapshot(document, snapshot):
    """Only exact saved IDs/text receive metadata from the same immutable version."""
    prior = {r['risk_item_id']: r for t in snapshot.get('tasks', []) for r in t['risk_items']}
    for task in document['tasks']:
        for risk in task['risk_items']:
            saved = prior.get(risk['risk_item_id'], {})
            if 'current_measure_items' in saved:
                if saved.get('current_measures') != risk['current_measures']:
                    raise DomainError('MEASURE_SNAPSHOT_MISMATCH', '평가표의 조치 기록을 확인해 주세요.', 503)
                risk['current_measure_items'] = copy.deepcopy(saved['current_measure_items'])
            measures = {m['measure_id']: m for m in saved.get('measures', [])}
            for measure in risk['measures']:
                previous = measures.get(measure['measure_id'], {})
                if 'implementation' in previous:
                    if previous['text'] != measure['text']:
                        raise DomainError('MEASURE_SNAPSHOT_MISMATCH', '대책의 이행 기록을 확인해 주세요.', 503)
                    measure['implementation'] = copy.deepcopy(previous['implementation'])
    return document


def measure_text(measure):
    text = measure['text']
    value = measure.get('implementation')
    if value is not None:
        text += ' [' + LABELS[value['status']] + ']'
        if value['status'] == 'implemented':
            text += f" · 확인자: {value['confirmed_by']} · 확인일: {value['confirmed_on']}"
        if value.get('note'):
            text += '\n기록: ' + value['note']
    return text


def has_tracking(risk):
    return 'current_measure_items' in risk or any('implementation' in m for m in risk.get('measures', []))


def tbm_risk_text(task, risk):
    text = f"작업: {task['name']}\n위험요인: {risk['hazard']}\n현재 조치(사용자 입력): {risk.get('current_measures') or '미입력 · 현장 확인 필요'}"
    for measure in risk.get('measures', []):
        label = measure_text(measure) if measure.get('implementation') else measure['text'] + ' [이행 미확인]'
        text += '\n채택한 추가 대책: ' + label
    return text + '\n대책 채택과 현장 이행은 별개입니다. 현장 확인 후 진행하세요.'


def review(document):
    items = []
    for task in document['tasks']:
        for risk in task['risk_items']:
            items.append({'task_id': task['task_id'], 'risk_item_id': risk['risk_item_id'],
                'hazard': risk['hazard'], 'current_measures': risk.get('current_measures'),
                'current_measure_items': risk.get('current_measure_items'),
                'adopted_measures': [{**m, 'implementation': m.get('implementation') or
                    {'status':'unconfirmed', 'confirmed_by':None, 'confirmed_on':None, 'note':None}}
                    for m in risk['measures']],
                'legacy_completed_date': risk.get('completed_date')})
    return {'contract_version':CONTRACT, 'assessment_id':document['assessment_id'],
        'version':document['version'], 'items':items, 'actual_measures_verified':False,
        'notice':'사용자 기록입니다. 채택·문서 저장·기존 완료일만으로 개별 대책의 이행을 확인하지 않습니다.'}
