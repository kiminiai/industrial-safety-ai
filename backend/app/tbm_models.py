"""TBM preparation only: user facts and immutable references remain separate."""
from datetime import date
import json
import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, model_serializer
from .tbm_media import MediaSnapshot, MAX_DOCUMENT_IMAGE_BYTES

MAX_SNAPSHOT_BYTES = 1024 * 1024
NOTICE = ('TBM 교육자료 준비용 초안입니다. 실제 회의·교육 실시, 참석, 조치 이행을 '
          '기록하거나 확인한 문서가 아닙니다. 현장 적합성은 담당자가 확인해야 합니다.')


def checked_text(value: str) -> str:
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Invalid Unicode.') from exc
    if any(ord(c) < 32 and c not in '\n\r\t' for c in value):
        raise ValueError('Unsupported control character.')
    return value  # Never strip, rewrite or infer user facts.


def nonblank(value: str) -> str:
    checked_text(value)
    if not value.strip():
        raise ValueError('Blank text is not accepted.')
    return value


def valid_id(value: str) -> str:
    checked_text(value)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}', value):
        raise ValueError('Use an existing, unpadded resource ID.')
    return value


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class AssessmentReference(InputModel):
    assessment_id: str = Field(min_length=1, max_length=120)
    version: int = Field(ge=1, le=2147483647, strict=True)
    _id = field_validator('assessment_id')(valid_id)


class EducationSection(InputModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=10000)
    reference_ids: list[str] = Field(default_factory=list, max_length=20)
    kind: Literal['user_input', 'reference', 'review_note', 'ai_proposal']
    _title = field_validator('title')(nonblank)
    _text = field_validator('text')(nonblank)

class EducationContent(InputModel):
    format_version: Literal['tbm-education-v1', 'tbm-education-v2', 'tbm-education-v3'] = 'tbm-education-v1'
    context_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    mode: Literal['extractive_template', 'user_edited']
    sections: list[EducationSection] = Field(min_length=1, max_length=40)
    model_generated: bool = Field(default=False, strict=True)
    meeting_status: Literal['not_recorded'] = 'not_recorded'
    notice: Literal[NOTICE] = NOTICE
    media: list[MediaSnapshot] = Field(default_factory=list, max_length=8)

    @model_serializer(mode='wrap')
    def preserve_legacy_shape(self, handler):
        value = handler(self)
        if not self.media:
            value.pop('media', None)
        return value

    @model_validator(mode='after')
    def generation_label(self):
        contains_ai = any(section.kind == 'ai_proposal' for section in self.sections)
        version = 'tbm-education-v3' if self.media else 'tbm-education-v2' if contains_ai else 'tbm-education-v1'
        if self.model_generated != contains_ai or self.format_version != version:
            raise ValueError('Content version and AI/media labels differ.')
        if (contains_ai or self.media) and self.mode != 'user_edited':
            raise ValueError('AI proposals must be explicitly reviewed and submitted through the edit API.')
        import base64
        if len({m.media_id for m in self.media}) != len(self.media):
            raise ValueError('Repeated media ID.')
        if sum(len(base64.b64decode(m.image_base64)) for m in self.media if m.image_base64) > MAX_DOCUMENT_IMAGE_BYTES:
            raise ValueError('Combined image bytes exceed the document limit.')
        return self

class EducationRequest(InputModel):
    expected_version: int = Field(ge=1, le=2147483646, strict=True)

class EducationEdit(EducationRequest):
    context_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    sections: list[EducationSection] = Field(min_length=1, max_length=40)


class PreparationInput(InputModel):
    site_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=300)
    work_date: str = Field(min_length=10, max_length=10)
    work_text: str = Field(min_length=1, max_length=7000)
    prepared_by: str | None = Field(default=None, max_length=100)
    weather: str | None = Field(default=None, max_length=1000)
    company_rules: str | None = Field(default=None, max_length=5000)
    work_plan: str | None = Field(default=None, max_length=5000)
    changes: str | None = Field(default=None, max_length=3000)
    additional_notes: str | None = Field(default=None, max_length=3000)
    assessment_reference: AssessmentReference | None = None
    reference_chunk_ids: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=20)
    _site = field_validator('site_id')(valid_id)
    _required = field_validator('title', 'work_text')(nonblank)

    @field_validator('prepared_by', 'weather', 'company_rules', 'work_plan', 'changes', 'additional_notes')
    @classmethod
    def preserve_optional(cls, value):
        return checked_text(value) if value is not None else None

    @field_validator('work_date')
    @classmethod
    def actual_date(cls, value):
        if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            raise ValueError('Use YYYY-MM-DD.')
        date.fromisoformat(value)
        return value

    @field_validator('reference_chunk_ids')
    @classmethod
    def distinct_ids(cls, values):
        if len(values) != len(set(values)):
            raise ValueError('Duplicate reference IDs.')
        return [valid_id(value) for value in values]


class PreparationUpdate(PreparationInput):
    expected_version: int = Field(ge=1, le=2147483646, strict=True)
    education: EducationContent | None = None


class ReferenceSnapshot(InputModel):
    reference_id: str
    kind: Literal['assessment_revision', 'enterprise_reference', 'public_reference']
    sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    data: dict


class PreparationDocument(InputModel):
    tbm_id: str = Field(min_length=1, max_length=120)
    version: int = Field(ge=1, le=2147483647, strict=True)
    document_state: Literal['draft'] = 'draft'
    input: PreparationInput
    references: list[ReferenceSnapshot]
    created_at: str
    updated_at: str
    warnings: list[str]
    meeting_status: Literal['not_recorded'] = 'not_recorded'
    attendance_recorded: Literal[False] = False
    measures_verified: Literal[False] = False
    model_generated: bool = Field(default=False, strict=True)
    automatic_weather: Literal[False] = False
    notice: str = NOTICE
    education: EducationContent | None = None
    _id = field_validator('tbm_id')(valid_id)

    @model_validator(mode='after')
    def reference_identity(self):
        if self.model_generated != bool(self.education and self.education.model_generated):
            raise ValueError('Document and education generation labels differ.')
        expected = list(self.input.reference_chunk_ids)
        assessment = self.input.assessment_reference
        if assessment is not None:
            expected.insert(0, f'assessment:{assessment.assessment_id}:v{assessment.version}')
        if [r.reference_id for r in self.references] != expected:
            raise ValueError('Reference snapshots must match the selected IDs in order.')
        for reference in self.references:
            value = reference.data
            if assessment is not None and reference.reference_id == expected[0]:
                if (reference.kind != 'assessment_revision'
                        or value.get('assessment_id') != assessment.assessment_id
                        or value.get('version') != assessment.version
                        or value.get('site_id') != self.input.site_id
                        or value.get('document_state') != 'saved'):
                    raise ValueError('Assessment reference identity differs from the input.')
            elif reference.kind == 'assessment_revision' or value.get('chunk_id') != reference.reference_id:
                raise ValueError('Source snapshot identity differs from the input.')
        return self


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def input_warnings(value: PreparationInput) -> list[str]:
    warnings = []
    if value.weather is None or not value.weather.strip():
        warnings.append('날씨 미입력: 필요할 때 사용자가 확인한 내용을 입력하세요.')
    if not value.reference_chunk_ids and value.assessment_reference is None:
        warnings.append('참고자료 미선택: 교육내용 생성 전에 작업에 맞는 근거를 선택하세요.')
    return warnings
