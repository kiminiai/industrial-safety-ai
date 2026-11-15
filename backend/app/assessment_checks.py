"""Non-blocking input checks, never a safety/approval/completion verdict."""
from typing import Literal
from pydantic import BaseModel, ConfigDict
from .models import AssessmentInput

POLICY_VERSION = 'assessment-input-checks-v1'
NOTICE = ('입력 누락 안내입니다. 값이 있다는 사실은 현장 조치 이행·안전성·제출·승인을 '
          '확인한 것이 아닙니다. 실제 현장정보는 작성자가 확인해야 합니다.')


class CheckWarning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str
    field: str
    task_index: int | None = None
    risk_index: int | None = None
    message: str


class AssessmentChecks(BaseModel):
    model_config = ConfigDict(extra='forbid')
    policy_version: str = POLICY_VERSION
    assessment_id: str | None = None
    version: int | None = None
    document_state: Literal['draft', 'saved']
    status: Literal['needs_input_review', 'no_missing_inputs_detected']
    warning_count: int
    risk_item_count: int
    warnings: list[CheckWarning]
    actual_measures_verified: Literal[False] = False
    safety_assessed: Literal[False] = False
    submission_assessed: Literal[False] = False
    source_modified: Literal[False] = False
    notice: str = NOTICE


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def check_assessment(value: AssessmentInput | dict) -> dict:
    """Read the submitted/saved document only. Do not fill from a source case.

    No automatic grade, completed state, rejection, or legal required-field claim.
    The policy is deterministic so replaying a save does not change its result.
    """
    document = value.model_dump(mode='json') if isinstance(value, AssessmentInput) else value
    warnings = []

    def warn(code, field, message, ti=None, ri=None):
        warnings.append(CheckWarning(code=code, field=field, message=message,
                                     task_index=ti, risk_index=ri))

    tasks = document.get('tasks', [])
    if not tasks:
        warn('TASKS_MISSING', 'tasks', '작업 내용을 입력·확인해 주세요.')
    risk_count = 0
    for ti, task in enumerate(tasks):
        risks = task.get('risk_items', [])
        if not risks:
            warn('RISK_ITEMS_MISSING', f'tasks.{ti}.risk_items',
                 '검토할 위험요인 항목이 없습니다. 작성 중인 작업을 확인해 주세요.', ti)
        for ri, risk in enumerate(risks):
            risk_count += 1
            prefix = f'tasks.{ti}.risk_items.{ri}'
            current = '\n'.join(risk['current_measure_items']) if risk.get('current_measure_items') is not None else risk.get('current_measures')
            if blank(current):
                warn('CURRENT_MEASURES_MISSING', prefix + '.current_measures',
                     '현재 현장의 안전조치를 확인해 입력해 주세요. 과거 사례로 자동 대체하지 않습니다.', ti, ri)
            if blank(risk.get('current_risk_level')):
                warn('CURRENT_RISK_LEVEL_MISSING', prefix + '.current_risk_level',
                     '현재 위험성 수준을 사업장 기준에 따라 직접 확인해 주세요.', ti, ri)
            if risk.get('measures') and blank(risk.get('expected_risk_level')):
                warn('EXPECTED_RISK_LEVEL_MISSING', prefix + '.expected_risk_level',
                     '개선대책을 작성한 항목의 개선 후 위험성 수준을 직접 확인해 주세요.', ti, ri)
    return AssessmentChecks(
        assessment_id=document.get('assessment_id'), version=document.get('version'),
        document_state=document['document_state'], risk_item_count=risk_count,
        status='needs_input_review' if warnings else 'no_missing_inputs_detected',
        warning_count=len(warnings), warnings=warnings,
    ).model_dump()


def attach_check_headers(response, document: dict) -> None:
    """Signal warnings without changing the existing JSON/snapshot contract."""
    result = check_assessment(document)
    response.headers['X-Assessment-Warning-Count'] = str(result['warning_count'])
    response.headers['X-Assessment-Review-Url'] = (
        f"/api/v1/assessments/{document['assessment_id']}/checks?version={document['version']}"
    )
    response.headers['Cache-Control'] = 'no-store'
