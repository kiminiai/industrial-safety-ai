"""Reviewed display media, copied into each saved revision; no network fetches."""
import base64
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
from typing import Literal
import warnings

from fastapi import Depends, Query, Response, Path as ApiPath
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from PIL import Image
from .errors import DomainError
from .public_sources import PublicSource, reference_url

MAX_IMAGE_BYTES = 256 * 1024
MAX_DOCUMENT_IMAGE_BYTES = 384 * 1024
MAX_CATALOG_BYTES = 8 * 1024 * 1024


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def clean_text(value):
    value.encode('utf-8')
    if not value.strip() or any(ord(c) < 32 and c not in '\n\r\t' for c in value):
        raise ValueError('Nonblank display text without control characters is required.')
    return value


def image_details(encoded):
    try:
        data = base64.b64decode(encoded, validate=True)
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise ValueError('An image must be at most 256KiB.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as opened:
                if opened.format not in ('PNG', 'JPEG') or getattr(opened, 'n_frames', 1) != 1:
                    raise ValueError('Use a single-frame PNG or JPEG.')
                width, height = opened.size
                if width * height > 6000000:
                    raise ValueError('Image dimensions exceed 6 million pixels.')
                mime = 'image/png' if opened.format == 'PNG' else 'image/jpeg'
                opened.verify()
            with Image.open(io.BytesIO(data)) as opened:
                opened.load()
        return data, mime, width, height
    except (OSError, SyntaxError, UnicodeError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('Invalid image content.') from exc


class MediaSnapshot(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    media_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$')
    kind: Literal['image', 'video_link']
    source: PublicSource
    caption: str = Field(min_length=1, max_length=600)
    reviewed_by: str = Field(min_length=1, max_length=100)
    reviewed_at: str = Field(min_length=20, max_length=40)
    image_base64: str | None = Field(default=None, max_length=349528)
    image_sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    mime_type: Literal['image/png', 'image/jpeg'] | None = None
    width: int | None = Field(default=None, ge=1, strict=True)
    height: int | None = Field(default=None, ge=1, strict=True)
    video_url: str | None = Field(default=None, max_length=2000)
    sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    _text = field_validator('caption', 'reviewed_by')(clean_text)

    @model_validator(mode='after')
    def integrity(self):
        source = self.source
        if (source.usage not in ('tbm', 'common') or source.reuse_review != 'allowed'
                or not source.reuse_basis or source.logistics_applicability != 'applicable'):
            raise ValueError('Only explicitly reviewed TBM display material may be selected.')
        for text in (source.title, source.publisher, source.reuse_basis):
            clean_text(text)
        if datetime.fromisoformat(self.reviewed_at.replace('Z', '+00:00')).utcoffset() is None:
            raise ValueError('Review timestamp needs a timezone.')
        if self.kind == 'image':
            if source.content_kind != 'image_dataset' or self.video_url is not None or self.image_base64 is None:
                raise ValueError('Image metadata is inconsistent.')
            raw, mime, width, height = image_details(self.image_base64)
            if (self.image_sha256 != hashlib.sha256(raw).hexdigest() or self.mime_type != mime
                    or self.width != width or self.height != height
                    or source.expected_sha256 not in (None, self.image_sha256)):
                raise ValueError('Image bytes, dimensions or fingerprint differ.')
        else:
            if (source.content_kind != 'video_link' or not self.video_url
                    or any(v is not None for v in (self.image_base64, self.image_sha256, self.mime_type, self.width, self.height))):
                raise ValueError('Video links must not contain embedded image/video bytes.')
            reference_url(self.video_url)
            if not self.video_url.startswith('https://'):
                raise ValueError('Video links require HTTPS.')
        if digest(self.model_dump(mode='json', exclude={'sha256'})) != self.sha256:
            raise ValueError('Media snapshot fingerprint differs.')
        return self

    def metadata(self):
        return self.model_dump(mode='json', exclude={'image_base64'})


class CatalogDocument(BaseModel):
    model_config = ConfigDict(extra='forbid')
    format_version: Literal['tbm-media-catalog-v1']
    items: list[MediaSnapshot] = Field(max_length=32)

    @model_validator(mode='after')
    def unique(self):
        if len({row.media_id for row in self.items}) != len(self.items):
            raise ValueError('Repeated media ID.')
        return self


class MediaSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    media_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$')
    sha256: str = Field(pattern=r'^[0-9a-f]{64}$')


class MediaEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(ge=1, le=2147483646, strict=True)
    selections: list[MediaSelection] = Field(max_length=8)


class MediaCatalog:
    def __init__(self, document=None):
        self.items = {row.media_id: row for row in document.items} if document else {}
        self.configured = document is not None

    @classmethod
    def from_path(cls, path):
        if not path:
            return cls()
        file = Path(path)
        if file.is_symlink() or any(p.is_symlink() for p in file.parents):
            raise ValueError('Use a regular private catalog file.')
        with file.open('rb') as stream:
            data = stream.read(MAX_CATALOG_BYTES + 1)
        if len(data) > MAX_CATALOG_BYTES:
            raise ValueError('TBM media catalog exceeds 8MiB.')
        return cls(CatalogDocument.model_validate_json(data))

    def select(self, selections):
        if not selections:
            return []
        if not self.configured:
            raise DomainError('TBM_MEDIA_NOT_CONFIGURED', '검토된 참고자료 목록이 연결되지 않았습니다.', 503)
        if len({s.media_id for s in selections}) != len(selections):
            raise DomainError('TBM_MEDIA_DUPLICATE', '같은 참고자료는 한 번만 선택하세요.', 422)
        result = []
        for selection in selections:
            row = self.items.get(selection.media_id)
            if row is None:
                raise DomainError('TBM_MEDIA_NOT_FOUND', '선택한 참고자료가 목록에 없습니다.', 404)
            if row.sha256 != selection.sha256:
                raise DomainError('TBM_MEDIA_CHANGED', '참고자료가 변경됐습니다. 다시 확인한 뒤 선택하세요.', 409)
            result.append(row)
        if sum(len(base64.b64decode(r.image_base64)) for r in result if r.image_base64) > MAX_DOCUMENT_IMAGE_BYTES:
            raise DomainError('TBM_MEDIA_TOO_LARGE', '한 자료에 넣는 이미지 합계는 384KiB 이하여야 합니다.', 422)
        return result


def install_media(api, tbm, catalog, dependencies, idempotency_dependency):
    from .tbm_models import PreparationUpdate, PreparationDocument
    from .tbm_education import edited_content

    @api.get('/tbm/media', dependencies=dependencies)
    def listing():
        return {'enabled': catalog.configured, 'items': [r.metadata() for r in catalog.items.values()],
                'notice': '참고 이미지·영상 링크입니다. 현장 사실·안전조치 이행을 입증하지 않습니다.'}

    @api.get('/tbm/media/{media_id}/image', dependencies=dependencies)
    def image_preview(media_id: str = ApiPath(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$'),
                      expected_sha256: str = Query(pattern=r'^[0-9a-f]{64}$')):
        item = catalog.select([MediaSelection(media_id=media_id, sha256=expected_sha256)])[0]
        return image_response(item)

    @api.put('/tbm/preparations/{tbm_id}/education/media', response_model=PreparationDocument, dependencies=dependencies)
    def edit(tbm_id: str, data: MediaEdit, key: str = Depends(idempotency_dependency)):
        doc = tbm.get(tbm_id, data.expected_version)
        if not doc['education']:
            raise DomainError('TBM_EDUCATION_REQUIRED', '먼저 교육자료 문장을 구성·저장하세요.', 422)
        # Resolve from the immutable server catalog, never from client claims about reuse permission.
        previous_request = tbm.saved_request(tbm_id, key)
        if previous_request is not None:
            media = (previous_request.get('education') or {}).get('media', [])
            original = [{k: m[k] for k in ('media_id', 'sha256')} for m in media]
            if original != [s.model_dump() for s in data.selections]:
                raise DomainError('IDEMPOTENCY_CONFLICT', '같은 요청 키를 다른 선택에 재사용했습니다.', 409)
            selected = [MediaSnapshot.model_validate(m) for m in media]
        else:
            selected = catalog.select(data.selections)
        from .tbm_models import EducationSection
        content = edited_content(doc['education']['context_sha256'],
            [EducationSection.model_validate(s) for s in doc['education']['sections']], selected)
        payload = PreparationUpdate(**doc['input'], expected_version=data.expected_version, education=content)
        return tbm.save(payload, key, tbm_id, resolved_media=selected)

    @api.get('/tbm/preparations/{tbm_id}/media/{media_id}/image', dependencies=dependencies)
    def saved_image(tbm_id: str, media_id: str, version: int = Query(ge=1, le=2147483647)):
        doc = tbm.get(tbm_id, version)
        selected = (doc.get('education') or {}).get('media', [])
        row = next((r for r in selected if r['media_id'] == media_id), None)
        if row is None:
            raise DomainError('TBM_MEDIA_NOT_FOUND', '해당 저장 버전의 참고자료가 없습니다.', 404)
        return image_response(MediaSnapshot.model_validate(row))


def image_response(item):
    if item.kind != 'image':
        raise DomainError('TBM_MEDIA_NOT_IMAGE', '이미지 자료가 아닙니다.', 422)
    return Response(base64.b64decode(item.image_base64), media_type=item.mime_type,
                    headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                             'Content-Disposition': 'inline', 'X-Media-SHA256': item.sha256})
