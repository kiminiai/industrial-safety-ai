"""Public-source handoff and content-addressed RAW staging, not a replacement DB.

No network call, extraction, model call or MySQL write happens in this module.
Shared material is stored once and can be selected for either service.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, parse_qsl
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .errors import DomainError

Usage = Literal['common', 'risk_assessment', 'tbm']
Purpose = Literal['risk_assessment', 'tbm']
LABELS = {'common': '공통', 'risk_assessment': '위험평가표', 'tbm': 'TBM 자료'}
MAX_RAW_BYTES = 64 * 1024 * 1024


def reference_url(value):
    if value is None:
        return value
    parsed = urlsplit(value)
    if (parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password
            or any(ord(c) < 32 for c in value)):
        raise ValueError('Use an HTTP(S) reference URL without credentials.')
    secret_names = {'key', 'servicekey', 'apikey', 'api_key', 'token', 'access_token', 'authorization', 'password', 'signature', 'sig'}
    if any(k.lower() in secret_names for k, _ in parse_qsl(parsed.query, keep_blank_values=True)):
        raise ValueError('Do not store API keys, access tokens or signed download URLs in source metadata.')
    return value


class PublicSource(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)
    source_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')
    title: str = Field(min_length=1, max_length=500)
    publisher: str = Field(min_length=1, max_length=200)
    source_url: str = Field(min_length=1, max_length=2000)
    usage: Usage
    content_kind: Literal['accident_case', 'guide', 'checklist', 'education',
                          'background_statistic', 'video_link', 'image_dataset']
    logistics_applicability: Literal['pending', 'applicable', 'out_of_scope'] = 'pending'
    reuse_review: Literal['pending', 'allowed', 'reference_only', 'prohibited'] = 'pending'
    reuse_basis: str | None = Field(default=None, max_length=2000)
    license_url: str | None = Field(default=None, max_length=2000)
    expected_sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @field_validator('source_url', 'license_url')
    @classmethod
    def public_urls_only(cls, value):
        return reference_url(value)

    @field_validator('reuse_basis')
    @classmethod
    def nonblank_basis(cls, value):
        if value is not None and not value.strip():
            raise ValueError('Reuse basis cannot be blank.')
        return value

    def routing(self, purpose: Purpose) -> dict:
        if purpose not in ('risk_assessment', 'tbm'):
            raise ValueError('Unknown service purpose.')
        matches = self.usage in ('common', purpose)
        if not matches or self.logistics_applicability == 'out_of_scope' or self.reuse_review == 'prohibited':
            decision = 'exclude'
        elif self.content_kind in ('background_statistic', 'video_link', 'image_dataset') or self.reuse_review == 'reference_only':
            decision = 'reference_only'
        elif self.logistics_applicability != 'applicable' or self.reuse_review != 'allowed' or not self.reuse_basis:
            decision = 'needs_review'
        else:
            decision = 'extract_after_staging'
        return {'source_id': self.source_id, 'usage': self.usage, 'label': LABELS[self.usage],
                'purpose': purpose, 'decision': decision, 'generation_ready': False,
                'notice': '공개/분류 여부만으로 가공 허용·원문 확보·생성 DB 적재가 완료되지는 않습니다.'}


def _create_once(path: Path, content: bytes):
    """Never overwrite an existing blob or follow a destination symlink."""
    if path.is_symlink():
        raise DomainError('UNSAFE_ASSET_PATH', '심볼릭 링크에는 원본을 기록하지 않습니다.', 422)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if not path.is_file() or path.read_bytes() != content:
            raise DomainError('ASSET_CONFLICT', '기존 원본 또는 메타데이터와 내용이 다릅니다.', 409)
        return False
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        # This function alone created this new path; leave no partial blob.
        path.unlink(missing_ok=True)
        raise
    return True


def stage_public_source(source: PublicSource, input_path: Path | str, archive_dir: Path | str) -> dict:
    """Stage a downloaded, operator-selected local file. No API success claim.

    The archive should be private and outside Git. DB loading is a later step.
    A same-byte asset shared by different source IDs has one raw blob.
    """
    input_path = Path(input_path)
    if input_path.is_symlink() or not input_path.is_file():
        raise DomainError('INVALID_RAW_FILE', '일반 원본 파일을 지정하세요.', 422)
    with input_path.open('rb') as stream:
        payload = stream.read(MAX_RAW_BYTES + 1)
    if not payload or len(payload) > MAX_RAW_BYTES:
        raise DomainError('RAW_SIZE_LIMIT', '원본은 0바이트 초과 64MiB 이하여야 합니다.', 422)
    sha = hashlib.sha256(payload).hexdigest()
    if source.expected_sha256 is not None and source.expected_sha256 != sha:
        raise DomainError('RAW_HASH_MISMATCH', '전달받은 해시와 실제 원본이 다릅니다.', 422)
    root = Path(archive_dir)
    if root.is_symlink() or any(p.is_symlink() for p in root.parents):
        raise DomainError('UNSAFE_ASSET_PATH', '원본 보관 경로의 심볼릭 링크를 확인하세요.', 422)
    root.mkdir(parents=True, exist_ok=True)
    manifest = source.model_dump()
    manifest.update(raw_sha256=sha, raw_bytes=len(payload), raw_filename=f'{sha}.bin',
                    usage_label=LABELS[source.usage], api_called=False, extracted=False,
                    db_ingested=False, generation_ready=False)
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode('utf-8')
    manifest_sha = hashlib.sha256(encoded).hexdigest()
    manifest_path = root / f'{source.source_id}-{manifest_sha}.json'
    # Validate metadata conflict before touching any asset.
    if manifest_path.is_symlink():
        raise DomainError('UNSAFE_ASSET_PATH', '메타데이터 경로를 확인하세요.', 422)
    if manifest_path.exists() and manifest_path.read_bytes() != encoded:
        raise DomainError('ASSET_CONFLICT', '기존 메타데이터와 내용이 다릅니다.', 409)
    created = _create_once(root / f'{sha}.bin', payload)
    _create_once(manifest_path, encoded)
    return {'raw_sha256': sha, 'raw_bytes': len(payload), 'created_raw': created,
            'manifest_filename': manifest_path.name, 'api_called': False,
            'db_ingested': False, 'generation_ready': False,
            'routes': [source.routing(p) for p in ('risk_assessment', 'tbm')]}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='공공자료 원본 보관: HTTP 호출/DB 적재는 수행하지 않음')
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--archive-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.manifest.open('rb') as stream:
            content = stream.read(32769)
        if len(content) > 32768:
            raise ValueError('Manifest exceeds 32KiB.')
        source = PublicSource.model_validate_json(content)
        result = stage_public_source(source, args.input, args.archive_dir)
    except (OSError, ValueError, DomainError) as exc:
        # Do not echo raw metadata, file paths, keys or source contents.
        parser.exit(2, f'실패: {getattr(exc, "code", "INVALID_SOURCE_INPUT")}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
