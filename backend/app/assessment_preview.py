"""Read-only projection of explicitly selected, successful AI draft candidates."""
import copy
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from .errors import DomainError
from .models import AssessmentInput, GeneratedDraft, Identifier, Short, StrictModel

CONTRACT_VERSION = 'assessment-preview-v1'
NOTICE = ('AI 참고 초안입니다. 과거 사례와 제안은 현재 현장의 조치 이행 사실이 아닙니다. '
          '현장 적합성과 위험성 수준은 사람이 확인해야 합니다.')


def task_description(work_text, task_name, conditions):
    """Remove only copied boundary fields, never deduplicate actual work steps.

    The generation record remains verbatim. A nonempty description is required
    before applying this display projection, so title-only input is preserved.
    """
    lines=work_text.splitlines(keepends=True)
    offset=0
    for line in lines:
        if line.strip()!=task_name.strip():break
        offset+=len(line)
    body=work_text[offset:]
    ending=conditions.strip()
    trimmed=body.rstrip()
    if ending and trimmed.endswith(ending):
        start=len(trimmed)-len(ending)
        if start==0 or trimmed[start-1] in '\r\n':
            body=trimmed[:start].rstrip('\r\n')
    return body if body.strip() else work_text


class PreviewRequest(StrictModel):
    site_id: Identifier
    title: Short
    task_name: Short
    selected_candidate_indexes: list[Annotated[int, Field(strict=True, ge=0, le=29)]] = Field(min_length=1, max_length=30)
    conditions: Annotated[str, Field(max_length=5000)] = ''
    author_name: Annotated[str, Field(max_length=100)] | None = None

    @model_validator(mode='after')
    def distinct_selection(self):
        if len(set(self.selected_candidate_indexes)) != len(self.selected_candidate_indexes):
            raise ValueError('Select distinct candidates from this run.')
        return self


class ReviewItem(StrictModel):
    risk_index: int
    candidate_index: int
    citation_chunk_ids: list[str]
    evidence: list[dict]
    suggested_current_measures: str | None
    proposed_reduction_measures: list[str]


class PreviewReview(StrictModel):
    run_id: str
    status: Literal['needs_human_review'] = 'needs_human_review'
    notice: str = NOTICE
    items: list[ReviewItem]


class AssessmentPreview(StrictModel):
    contract_version: Literal['assessment-preview-v1'] = CONTRACT_VERSION
    payload: AssessmentInput
    review: PreviewReview
    assessment_created: Literal[False] = False
    model_called: Literal[False] = False
    safety_assessed: Literal[False] = False


def build_preview(run: dict, request: PreviewRequest) -> AssessmentPreview:
    if run.get('status') != 'succeeded':
        raise DomainError('DRAFT_NOT_READY', '성공한 AI 초안에서 항목을 선택해 주세요.', 409)
    try:
        generated = GeneratedDraft.model_validate(run['data'])
        work_text = run['work_text']
        if not isinstance(work_text, str) or not work_text.strip() or len(work_text) > 10000:
            raise ValueError('Invalid stored work text.')
        if not isinstance(run['evidence'], list) or not 1 <= len(run['evidence']) <= 10:
            raise ValueError('Invalid stored evidence.')
        evidence = {item['chunk_id']: item for item in run['evidence']}
        if len(evidence) != len(run['evidence']):
            raise ValueError('Ambiguous stored evidence.')
        if any(cid not in evidence for candidate in generated.candidates for cid in candidate.citation_chunk_ids):
            raise ValueError('Foreign citation.')
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise DomainError('INVALID_DRAFT_RECORD', '저장된 초안과 근거 연결을 확인해 주세요.', 502) from exc
    if any(i >= len(generated.candidates) for i in request.selected_candidate_indexes):
        raise DomainError('INVALID_CANDIDATE_SELECTION', '이 초안에 존재하는 항목을 다시 선택해 주세요.', 422)

    risks, reviews = [], []
    for risk_index, candidate_index in enumerate(request.selected_candidate_indexes):
        candidate = generated.candidates[candidate_index]
        citations = list(dict.fromkeys(candidate.citation_chunk_ids))
        # Reference/current-measure suggestions remain in review only. All actual
        # site facts and measures require explicit human input in the editor.
        risks.append({'origin_run_id': run['run_id'], 'hazard': candidate.hazard})
        reviews.append(ReviewItem(risk_index=risk_index, candidate_index=candidate_index,
            citation_chunk_ids=citations, evidence=[copy.deepcopy(evidence[cid]) for cid in citations],
            suggested_current_measures=candidate.suggested_current_measures,
            proposed_reduction_measures=candidate.proposed_reduction_measures))
    payload = AssessmentInput(site_id=request.site_id, title=request.title, author_name=request.author_name,
        document_state='draft', tasks=[{'name': request.task_name, 'description': task_description(work_text,request.task_name,request.conditions),
                                      'conditions': request.conditions, 'risk_items': risks}])
    return AssessmentPreview(payload=payload, review=PreviewReview(run_id=run['run_id'], items=reviews))
