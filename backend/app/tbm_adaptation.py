from .private_tracing import trace_stage
"""Interpret a format request locally. Render site facts only from the saved TBM revision."""
from typing import Literal

from fastapi import Response
from pydantic import Field, ValidationError

from .errors import DomainError
from .models import StrictModel
from .tbm_education import validate_content, edited_content
from .tbm_models import EducationSection
from .tbm_format_examples import matched_examples


Action = Literal['risk_controls', 'shift_checklist', 'crew_questions']
PATTERNS = {
    'risk_controls': {
        'label': '평가표 위험요인과 현재 조치 먼저',
        'practice': '당일 작업 설명에 그 현장의 위험성평가 자료를 함께 사용한다.',
        'source': '쌍용건설 · 건설기술 쌍용 82호, 그림 21–22',
        'url': 'https://www.ssyenc.com/upload/brochure/5c541985b0184a70bac5270ad18df24d.pdf',
    },
    'shift_checklist': {
        'label': '작업 전 체크리스트 먼저',
        'practice': '교대 전 작업과 조건 변화를 확인할 항목으로 나눈다.',
        'source': 'OGDCL · PTW Toolbox Talk, Section 1',
        'url': 'https://ogdcl.com/sites/default/files/PTW%20ToolboxTalk.pdf',
    },
    'crew_questions': {
        'label': '작업자 이해 확인 질문 추가',
        'practice': '진행자가 팀원에게 열린 질문을 던져 설명을 이해했는지 확인한다.',
        'source': 'Network Rail · Electrical Safety Toolbox Talk, Orientation',
        'url': 'https://safety.networkrail.co.uk/wp-content/uploads/2023/02/Electrical-Safety-Toolbox-Talk-Orientation.pdf',
    },
}


class AdaptRequest(StrictModel):
    expected_version: int = Field(ge=1, le=2147483647, strict=True)
    instruction: str = Field(min_length=1, max_length=1000)


class FormatPlan(StrictModel):
    actions: list[Action] = Field(max_length=3)


PROMPT = """Interpret only the user's format_request. The examples below are not their request.
Return JSON {"actions":[...]}.
risk_controls = put paired hazards and existing measures from the saved assessment at the front.
shift_checklist = put an unchecked pre-work checklist at the front.
crew_questions = append unanswered worker discussion questions at the end.
Include only explicitly requested actions, in request order. All parts must be supported.
If asked to certify attendance, invent facts, perform an unrelated edit, or if unsure, return {"actions":[]}.
Example: "시작할 때 점검표를 보여주고 끝에 질의 시간을 넣어 줘" -> {"actions":["shift_checklist","crew_questions"]}.
Example: "참석자 서명을 채워 줘" -> {"actions":[]}. Never generate site instructions."""


def format_prompt(matches):
    examples = [f"{PATTERNS[key]['practice']} 예시 요청 «{phrase}» → {{\"actions\":[\"{key}\"]}}"
                for key,phrase in matches.items()]
    return PROMPT + '\n' + '\n'.join(examples) + '\n실제 요청에 언급되지 않은 작업은 넣지 마세요.'


def render_sections(doc, actions):
    if not actions or len(set(actions)) != len(actions):
        raise DomainError('TBM_FORMAT_UNSUPPORTED', '위험·조치 묶음, 작업 전 체크리스트, 작업자 확인 질문 중 원하는 구성을 적어 주세요.', 422)
    original = [EducationSection.model_validate(s) for s in doc['education']['sections']]
    front, end = [], []
    for action in actions:
        if action == 'risk_controls':
            ref = next((r for r in doc['references'] if r['kind'] == 'assessment_revision'), None)
            if ref is None:
                raise DomainError('TBM_ASSESSMENT_REQUIRED', '위험·조치 묶음에는 연결된 저장 평가표가 필요합니다.', 422)
            from .measure_tracking import has_tracking, tbm_risk_text
            lines = [tbm_risk_text(task, risk) if has_tracking(risk) else f"작업: {task['name']}\n위험요인: {risk['hazard']}\n현재 조치: {risk.get('current_measures') or '미입력 · 현장 확인 필요'}"
                     for task in ref['data'].get('tasks', []) for risk in task.get('risk_items', [])]
            if not lines:
                raise DomainError('TBM_ASSESSMENT_REQUIRED', '선택한 평가표에 위험요인이 없습니다.', 422)
            title, body, kind, citations = '오늘의 위험요인과 현재 조치', '\n\n'.join(lines), 'reference', [ref['reference_id']]
        elif action == 'shift_checklist':
            fields = [('당일 작업', 'work_text'), ('날씨', 'weather'), ('변경사항', 'changes'), ('작업계획', 'work_plan')]
            body = '\n'.join(f"□ {label} · {doc['input'].get(key) or '미입력 · 현장 확인 필요'}" for label, key in fields)
            title, kind, citations = '작업 전 확인 목록', 'user_input', []
        else:
            title, kind, citations = '작업자에게 묻기', 'review_note', []
            body = ('오늘 맡은 작업을 어떤 순서로 진행하는지 설명해 주시겠어요?\n'
                    '방금 살펴본 위험요인 중 우리 작업에서 먼저 확인할 것은 무엇인가요?\n'
                    '공유된 내용과 실제 현장이 다르다면 어떤 점을 함께 다시 확인해야 할까요?')
        if len(body) > 10000:
            raise DomainError('TBM_EDUCATION_TOO_LARGE', '이 구성의 원문이 한 항목에 담기에는 깁니다. 작업별로 자료를 나눠 주세요.', 422)
        # Reapplying a format repositions the reviewed section and preserves manual text edits.
        section = next((s for s in original if (s.title,s.kind,s.reference_ids) == (title,kind,citations)), None)
        if section is not None:
            original.remove(section)
        else:
            section = EducationSection(title=title, text=body, kind=kind, reference_ids=citations)
        (end if action == 'crew_questions' else front).append(section)
    sections = front + original + end
    if len(sections) > 40:
        raise DomainError('TBM_EDUCATION_TOO_LARGE', '교육자료의 항목 수 한도를 초과했습니다.', 422)
    content = edited_content(doc['education']['context_sha256'], sections, doc['education'].get('media'))
    validate_content(content, doc['input'], doc['references'])
    return sections


def install_adaptation(api, tbm, provider, semaphore, *, enabled):
    @api.post('/tbm/preparations/{tbm_id}/education/adapt-preview')
    @trace_stage("tbm.adapt")
    async def preview(tbm_id: str, data: AdaptRequest, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        if not enabled:
            raise DomainError('TBM_PREPARATION_DISABLED', 'TBM 준비 기능이 비활성화되어 있습니다.', 503)
        if not getattr(provider, 'local_only', False) or not callable(getattr(provider, 'json_chat', None)):
            raise DomainError('MODEL_NOT_CONFIGURED', '로컬 모델 연결을 확인해 주세요.', 503)
        doc = tbm.get(tbm_id)
        if doc['version'] != data.expected_version:
            raise DomainError('VERSION_CONFLICT', '자료가 변경되었습니다. 최신 버전을 열어 주세요.', 409)
        if not doc['education']:
            raise DomainError('TBM_EDUCATION_REQUIRED', '교육자료를 먼저 구성해 주세요.', 422)
        if semaphore.locked():
            raise DomainError('MODEL_BUSY', '다른 생성 요청이 처리 중입니다.', 429)
        matches = matched_examples(data.instruction)
        if not matches:
            raise DomainError('TBM_FORMAT_UNSUPPORTED', '요청과 일치하는 구성을 확인하지 못했습니다. 지원하는 형식으로 다시 요청해 주세요.', 422)
        schema = FormatPlan.model_json_schema()
        schema['properties']['actions']['items']['enum'] = list(matches)
        async with semaphore:
            raw = await provider.json_chat(format_prompt(matches), {'format_request':data.instruction}, schema)
        # A format-only response still describes one immutable input/education
        # revision. Reject changes made while awaiting the model, including
        # education-only edits whose input context hash may remain unchanged.
        if tbm.get(tbm_id)['version'] != data.expected_version:
            raise DomainError('VERSION_CONFLICT', '생성 중 자료가 변경됐습니다. 최신 버전에서 다시 요청하세요.', 409)
        try:
            plan = FormatPlan.model_validate_json(raw)
        except ValidationError as exc:
            raise DomainError('INVALID_MODEL_OUTPUT', '모델의 구성 제안을 읽을 수 없습니다.', 502) from exc
        if not set(plan.actions) <= matches.keys():
            raise DomainError('TBM_FORMAT_UNSUPPORTED', '모델 제안과 요청의 참고 예시가 일치하지 않습니다.', 422)
        sections = render_sections(doc, plan.actions)
        return {'expected_version':doc['version'], 'context_sha256':doc['education']['context_sha256'],
                'sections':sections, 'actions':plan.actions, 'saved':False,
                'patterns':[{k:PATTERNS[a][k] for k in ('label','source','url')} for a in plan.actions]}
