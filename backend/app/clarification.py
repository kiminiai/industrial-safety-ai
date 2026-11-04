"""Optional, rule-based clarification; never a safety/relevance classifier.

User answers and source statements remain separate. No LLM, DB writes, label
changes or automatic exclusion. Missing fields are explicit client requests,
not an assertion that a fact is absent from arbitrary Korean prose.
"""
import hashlib
import json
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

POLICY_VERSION = 'clarification-v1'
ContextField = Literal['equipment', 'work_method', 'work_location', 'work_conditions']
FIELD_LABELS = {
    'equipment': '사용 장비 또는 운반 방법',
    'work_method': '수행할 작업과 작업 순서',
    'work_location': '작업 장소',
    'work_conditions': '확인한 작업 조건',
}
QUESTIONS = {
    'equipment': '어떤 장비나 방법을 사용하나요? 입력한 내용에 있다면 그 내용을 확인해 주세요.',
    'work_method': '구체적으로 어떤 작업을 어떤 순서로 하나요?',
    'work_location': '작업이 이루어지는 장소는 어디인가요?',
    'work_conditions': '실제로 확인한 주변 상태나 작업 조건이 있나요?',
}
UNKNOWN_VALUES = {'모름', '몰라요', '알수없음', '알 수 없음', '아직 모름', 'unknown'}


def checked_text(value: str) -> str:
    # A malformed Unicode surrogate must become 422, not crash JSON/digest code.
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('Invalid Unicode text.') from exc
    if '\x00' in value:
        raise ValueError('NUL is not accepted in text.')
    return value


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class ContextAnswer(InputModel):
    field: ContextField
    status: Literal['provided', 'unknown', 'not_applicable']
    value: Annotated[str, Field(max_length=1000)] | None = None

    @field_validator('value')
    @classmethod
    def clean_value(cls, value):
        return checked_text(value).strip() if value is not None else None

    @model_validator(mode='after')
    def consistent_answer(self):
        if self.status == 'provided':
            if not self.value or self.value.lower() in UNKNOWN_VALUES:
                raise ValueError('A provided answer requires a concrete value; use unknown otherwise.')
        elif self.value is not None:
            raise ValueError('Unknown/not_applicable answers must not carry a value.')
        return self


class WorkContext(InputModel):
    work_text: Annotated[str, Field(min_length=1, max_length=7000)]
    answers: list[ContextAnswer] = Field(default_factory=list, max_length=4)

    @field_validator('work_text')
    @classmethod
    def valid_work(cls, value):
        checked_text(value)
        if not value.strip():
            raise ValueError('Work text cannot be blank.')
        return value  # Preserve the exact submitted text separately from the query.

    @model_validator(mode='after')
    def distinct_answers_and_length(self):
        fields = [answer.field for answer in self.answers]
        if len(fields) != len(set(fields)):
            raise ValueError('Send one current answer per field; do not append conflicting history.')
        if len(effective_query(self)) > 10000:
            raise ValueError('Combined search text exceeds 10000 characters.')
        return self


class ClarificationRequest(WorkContext):
    requested_fields: list[ContextField] = Field(default_factory=list, max_length=4)
    catalog_ids: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=10)
    max_questions: int = Field(default=2, ge=1, le=3, strict=True)

    @field_validator('catalog_ids')
    @classmethod
    def valid_catalog_ids(cls, values):
        for value in values:
            checked_text(value)
            if not value.strip() or value != value.strip():
                raise ValueError('Source IDs must be nonblank and unpadded.')
        return values

    @model_validator(mode='after')
    def unique_requests(self):
        for values in (self.requested_fields, self.catalog_ids):
            if len(values) != len(set(values)):
                raise ValueError('Duplicate requested fields or source IDs.')
        return self


class RefinedSearchRequest(WorkContext):
    limit: int = Field(default=5, ge=1, le=20, strict=True)


def effective_query(context: WorkContext) -> str:
    values = {a.field: a.value for a in context.answers if a.status == 'provided'}
    # Canonical field order: reordering the JSON list must not change BM25 input.
    extra = [f'{FIELD_LABELS[field]}: {values[field]}' for field in FIELD_LABELS if field in values]
    original = context.work_text.strip()
    return original if not extra else original + '\n사용자가 확인한 작업정보:\n' + '\n'.join(extra)


def context_record(context: WorkContext) -> dict:
    query = effective_query(context)
    ordered = sorted((a.model_dump() for a in context.answers), key=lambda a: a['field'])
    canonical = json.dumps({'original_work_text': context.work_text, 'answers': ordered},
                           ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return {
        'original_work_text': context.work_text,
        'answers': ordered,
        'effective_query': query,
        'query_sha256': hashlib.sha256(query.encode()).hexdigest(),
        'context_sha256': hashlib.sha256(canonical.encode()).hexdigest(),
        'provenance': 'user_supplied_not_source_document',
        'unknown_fields': [a['field'] for a in ordered if a['status'] == 'unknown'],
        'not_applicable_fields': [a['field'] for a in ordered if a['status'] == 'not_applicable'],
    }


def source_check(item: dict) -> dict:
    """Flag only the specific abstract wording discussed in issue #1.

    No match means NOT REVIEWED, not 'specific', relevant, or safe. A flag does
    not relabel the dataset or prevent a person from examining the original.
    """
    hazard = item['hazard']
    compact = ''.join(hazard.split())
    flag = '작업환경의일시적변화' in compact and '부상' in compact
    return {
        'catalog_id': item['catalog_id'], 'chunk_id': item['chunk_id'],
        'original_hazard': hazard,
        'status': 'needs_source_detail' if flag else 'not_reviewed',
        'reason_code': 'ABSTRACT_ENVIRONMENT_CHANGE_PATTERN' if flag else None,
        'relevance': 'not_assessed',
        'question_for': 'source_owner' if flag else None,
        'question': ('원본의 작업 환경 변화는 구체적으로 무엇이며, 어떤 원인과 상황에서 부상이 발생하나요?'
                     if flag else None),
        'rule_based': True,
    }


def clarify(repo, request: ClarificationRequest) -> dict:
    answered = {a.field for a in request.answers}
    missing = [field for field in request.requested_fields if field not in answered]
    shown = missing[:request.max_questions]
    # Read authoritative source values; never accept a client-written source quote.
    sources = [source_check(repo.catalog_item(cid)) for cid in request.catalog_ids]
    gaps = []
    if missing:
        gaps.append('user_information_needed')
    if any(s['status'] == 'needs_source_detail' for s in sources):
        gaps.append('source_information_needed')
    record = context_record(request)
    if record['unknown_fields']:
        gaps.append('user_information_still_unknown')
    return {
        'policy_version': POLICY_VERSION,
        'categories': gaps,
        'context': record,
        'user_questions': [
            {'field': field, 'question_for': 'user', 'question': QUESTIONS[field],
             'answer_statuses': ['provided', 'unknown', 'not_applicable']}
            for field in shown
        ],
        'remaining_requested_fields': missing[len(shown):],
        'source_checks': sources,
        'relevance_assessed': False,
        'ranking_changed': False,
        'source_modified': False,
        'notice': '입력 확인을 위한 규칙 기반 안내입니다. 관련성·현장 안전성 판단이 아니며, 질문 응답으로 원본 설명이 보완되지는 않습니다.',
    }


class ContextRecord(InputModel):
    original_work_text: str
    answers: list[ContextAnswer]
    effective_query: str
    query_sha256: str
    context_sha256: str
    provenance: Literal['user_supplied_not_source_document']
    unknown_fields: list[ContextField]
    not_applicable_fields: list[ContextField]


class UserQuestion(InputModel):
    field: ContextField
    question_for: Literal['user']
    question: str
    answer_statuses: list[Literal['provided', 'unknown', 'not_applicable']]


class SourceCheck(InputModel):
    catalog_id: str
    chunk_id: str
    original_hazard: str
    status: Literal['needs_source_detail', 'not_reviewed']
    reason_code: Literal['ABSTRACT_ENVIRONMENT_CHANGE_PATTERN'] | None
    relevance: Literal['not_assessed']
    question_for: Literal['source_owner'] | None
    question: str | None
    rule_based: Literal[True]


class ClarificationResponse(InputModel):
    policy_version: str
    categories: list[Literal['user_information_needed', 'source_information_needed', 'user_information_still_unknown']]
    context: ContextRecord
    user_questions: list[UserQuestion]
    remaining_requested_fields: list[ContextField]
    source_checks: list[SourceCheck]
    relevance_assessed: Literal[False]
    ranking_changed: Literal[False]
    source_modified: Literal[False]
    notice: str


class RefinedSearchResponse(InputModel):
    items: list[dict]
    state: Literal['results', 'no_results']
    search: dict | None
    notice: str
    request_context: ContextRecord
