"""Classify a user's TBM message into fields they can review before saving."""
from typing import Literal

from fastapi import Response
from pydantic import Field, ValidationError

from .errors import DomainError
from .models import StrictModel


FieldName = Literal['work_text', 'weather', 'work_plan', 'company_rules', 'changes', 'additional_notes']
LABELS = {
    'work_text': '당일 작업', 'weather': '날씨', 'work_plan': '작업계획',
    'company_rules': '회사 안전 기준', 'changes': '변경사항', 'additional_notes': '추가 안내',
}
LIMITS = {'work_text': 7000, 'weather': 1000, 'work_plan': 5000,
          'company_rules': 5000, 'changes': 3000, 'additional_notes': 3000}


class Message(StrictModel):
    message: str = Field(min_length=1, max_length=2000)
    filled_fields: list[FieldName] = Field(default_factory=list, max_length=6)


class Suggestion(StrictModel):
    field: FieldName
    quote: str = Field(min_length=1, max_length=2000)


class Suggestions(StrictModel):
    proposals: list[Suggestion] = Field(max_length=6)


def install_assistant(api, provider, semaphore, *, enabled):
    @api.post('/tbm/assistant')
    async def assist(data: Message, response: Response):
        if not enabled:
            raise DomainError('TBM_PREPARATION_DISABLED', 'TBM 준비 기능이 비활성화되어 있습니다.', 503)
        if not getattr(provider, 'local_only', False) or not callable(getattr(provider, 'json_chat', None)):
            raise DomainError('MODEL_NOT_CONFIGURED', '로컬 모델이 연결되지 않았습니다.', 503)
        if semaphore.locked():
            raise DomainError('MODEL_BUSY', '다른 생성 요청이 처리 중입니다.', 429)

        prompt = ('사용자가 직접 말한 사실을 TBM 입력 칸에 분류하세요. quote는 사용자 message의 정확한 부분 문자열이어야 합니다. '
                  '추론하거나 조언을 추가하지 마세요. 알 수 없으면 빈 목록을 반환하세요. 필드별 제안은 한 개입니다. '
                  'Classify the Korean user message into TBM fields. Never translate or rewrite the quote. '
                  'For a message containing one weather fact, copy the full original message exactly as quote. '
                  'Example input message: 날씨는 맑습니다. Example output: '
                  '{"proposals":[{"field":"weather","quote":"날씨는 맑습니다."}]}. '
                  'Use only field identifiers from field_labels. If unsure return {"proposals":[]}.')
        async with semaphore:
            raw = await provider.json_chat(prompt, {'message': data.message, 'field_labels': LABELS},
                                           Suggestions.model_json_schema())
        try:
            result = Suggestions.model_validate_json(raw)
        except ValidationError as exc:
            raise DomainError('INVALID_MODEL_OUTPUT', '모델의 입력 분류 결과를 확인할 수 없습니다.', 502) from exc

        proposed_fields = set()
        valid = []
        for item in result.proposals:
            if item.field in proposed_fields or item.quote not in data.message or len(item.quote) > LIMITS[item.field]:
                continue
            proposed_fields.add(item.field)
            valid.append({'field': item.field, 'label': LABELS[item.field], 'text': item.quote})

        present = set(data.filled_fields) | proposed_fields
        next_field = next((field for field in ('work_text', 'changes', 'weather') if field not in present), None)
        next_question = (f'다음으로 {LABELS[next_field]}에 대해 알려 주세요.' if next_field
                         else '반영할 항목을 확인하고 준비 정보를 저장해 주세요.')
        message = ('작성하신 내용에서 입력 후보를 찾았습니다. ' if valid
                   else '입력할 내용을 짧은 문장으로 다시 알려 주세요. ')
        response.headers['Cache-Control'] = 'no-store'
        return {'proposals': valid, 'reply': message + next_question, 'saved': False}
