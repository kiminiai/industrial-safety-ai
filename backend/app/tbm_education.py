"""Versioned, extractive education drafts; no LLM or inferred site facts."""
import hashlib
from .errors import DomainError
from .measure_tracking import has_tracking, tbm_risk_text
from .tbm_models import (checked_text, canonical, NOTICE, EducationSection,
                         EducationContent, EducationRequest, EducationEdit)

def context_hash(inputs, references):
    return hashlib.sha256(canonical({'input': inputs, 'references': references}).encode('utf-8')).hexdigest()

def validate_content(content, inputs, references):
    if content.context_sha256 != context_hash(inputs, references):
        raise DomainError('TBM_EDUCATION_CONTEXT_CHANGED', '작업조건 또는 근거가 바뀌었습니다. 교육자료를 다시 확인하세요.', 409)
    known = {r['reference_id'] for r in references}
    for section in content.sections:
        ids = section.reference_ids
        if len(ids) != len(set(ids)) or not set(ids) <= known:
            raise DomainError('INVALID_TBM_CITATION', '선택하지 않은 참고자료는 인용할 수 없습니다.', 422)
        if (section.kind == 'reference' and not ids) or (section.kind not in ('reference', 'ai_proposal') and ids):
            raise DomainError('INVALID_TBM_CITATION', '참고 문장과 사용자 입력의 출처를 구분하세요.', 422)
        for value in (section.title, section.text, *ids):
            checked_text(value)
    if len(canonical(content.model_dump(exclude={'media'})).encode('utf-8')) > 300000:
        raise DomainError('TBM_EDUCATION_TOO_LARGE', '교육자료 용량 한도를 초과했습니다.', 422)
    if content.mode == 'extractive_template':
        expected = build_content({'input':inputs, 'references':references})
        if content != expected:
            raise DomainError('TBM_TEMPLATE_CONTENT_CHANGED', '수정한 문장은 사용자 편집본으로 저장하세요.', 422)

def build_content(document):
    inputs, refs = document['input'], document['references']
    sections = []
    for key, title in [('work_text', '당일 작업'), ('weather', '사용자 입력 날씨'),
                       ('company_rules', '회사 기준'), ('work_plan', '작업계획'),
                       ('changes', '사용자 입력 변경사항'), ('additional_notes', '추가 안내')]:
        value = inputs.get(key)
        sections.append(EducationSection(title=title, text=value if value and value.strip() else '미입력 · 진행자 확인 필요', kind='user_input'))
    for ref in refs:
        data = ref['data']
        if ref['kind'] == 'assessment_revision':
            # Saved user-authored assessment, not automatic approval or safety verification.
            lines = []
            for task in data.get('tasks', []):
                for risk in task.get('risk_items', []):
                    lines.append(tbm_risk_text(task, risk) if has_tracking(risk) else str(risk.get('hazard', '')))
            text = '\n'.join(lines) or '참조 평가표에 위험요인이 없습니다. 진행자가 확인하세요.'
        else:
            text = data.get('text')
        if not isinstance(text, str) or not text.strip():
            raise DomainError('TBM_REFERENCE_TEXT_MISSING', '참고자료의 원문을 확인하세요.', 422)
        if len(text) > 10000:
            raise DomainError('TBM_REFERENCE_TOO_LONG', '긴 원문은 적합한 단위로 나누어 선택하세요.', 422)
        sections.append(EducationSection(title='참고자료 · 현장 적용성 검토 필요',
            text=text, kind='reference', reference_ids=[ref['reference_id']]))
    sections.append(EducationSection(title='진행자 검토', text=NOTICE, kind='review_note'))
    content = EducationContent(context_sha256=context_hash(inputs, refs), mode='extractive_template', sections=sections)
    return content

def edited_content(context_sha256, sections, media=None):
    contains_ai = any(section.kind == 'ai_proposal' for section in sections)
    return EducationContent(context_sha256=context_sha256, mode='user_edited', sections=sections,
        format_version='tbm-education-v3' if media else 'tbm-education-v2' if contains_ai else 'tbm-education-v1',
        model_generated=contains_ai, media=media or [])


def install_education_routes(api, tbm, dependencies, idempotency_dependency):
    from fastapi import Depends
    from .tbm_models import PreparationUpdate, PreparationDocument

    @api.post('/tbm/preparations/{tbm_id}/education', response_model=PreparationDocument, dependencies=dependencies)
    def generate(tbm_id: str, data: EducationRequest, key: str = Depends(idempotency_dependency)):
        # Read the requested immutable revision so retries use the same input.
        doc = tbm.get(tbm_id, data.expected_version)
        content = build_content(doc)
        if (doc.get('education') or {}).get('media'):
            content = edited_content(content.context_sha256, content.sections, doc['education']['media'])
        payload = PreparationUpdate(**doc['input'], expected_version=data.expected_version, education=content)
        return tbm.save(payload, key, tbm_id)

    @api.put('/tbm/preparations/{tbm_id}/education', response_model=PreparationDocument, dependencies=dependencies)
    def edit(tbm_id: str, data: EducationEdit, key: str = Depends(idempotency_dependency)):
        doc = tbm.get(tbm_id, data.expected_version)
        content = edited_content(data.context_sha256, data.sections, (doc.get('education') or {}).get('media'))
        validate_content(content, doc['input'], doc['references'])
        payload = PreparationUpdate(**doc['input'], expected_version=data.expected_version, education=content)
        return tbm.save(payload, key, tbm_id)
