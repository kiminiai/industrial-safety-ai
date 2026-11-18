"""Operator-run public GET collection. No company data, DB writes or model calls.

Endpoints and response paths must be copied from the approved provider contract;
no guessed KOSHA endpoint is enabled. Run artifacts belong outside the repository.
"""
from __future__ import annotations
import hashlib
import ipaddress
import json
import os
import re
import socket
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlsplit, unquote
import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .errors import DomainError
from .public_sources import PublicSource, MAX_RAW_BYTES, _create_once, reference_url, stage_public_source

# Exact hosts, not suffix matching. Adding another host requires operator review.
OFFICIAL_HOSTS = frozenset({'apis.data.go.kr', 'api.odcloud.kr', 'www.data.go.kr',
    'www.kosha.or.kr', 'kosha.or.kr', 'portal.kosha.or.kr',
    'www.moel.go.kr', 'moel.go.kr', 'www.nlic.go.kr'})
SECRET_FIELDS = frozenset({'key', 'servicekey', 'apikey', 'api_key', 'token',
    'access_token', 'authorization', 'password', 'signature', 'sig'})


def failure(code: str, status: int = 422) -> DomainError:
    return DomainError(code, '공공자료 수집 설정·응답을 확인하세요. 원문·인증키는 오류에 출력하지 않습니다.', status)


def safe_endpoint(value: str) -> str:
    reference_url(value)
    p = urlsplit(value)
    if p.scheme != 'https' or p.hostname not in OFFICIAL_HOSTS or p.port not in (None, 443) or p.fragment:
        raise ValueError('Use an exact approved HTTPS host without fragments.')
    if '\\' in value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError('URL contains unsupported whitespace/characters.')
    return value


def resolve_public(host: str) -> None:
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise failure('PUBLIC_DNS_FAILED', 503) from None
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise failure('PUBLIC_ADDRESS_REJECTED')


def strict_json(payload: bytes):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError('Duplicate JSON key.')
            out[key] = value
        return out
    def constant(_):
        raise ValueError('Non-finite JSON constant.')
    try:
        result = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=pairs, parse_constant=constant)
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
        return result
    except (ValueError, UnicodeError, RecursionError):
        raise failure('PUBLIC_JSON_INVALID', 502) from None


def at_path(value, path: list[str]):
    try:
        for key in path:
            if not isinstance(value, dict):
                raise KeyError
            value = value[key]
        return value
    except (KeyError, TypeError):
        raise failure('PUBLIC_RESPONSE_SCHEMA_MISMATCH', 502) from None


class CollectionPlan(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    source: PublicSource
    endpoint: str = Field(max_length=2000)
    mode: Literal['json_pages', 'file']
    params: dict[str, str] = Field(default_factory=dict, max_length=20)
    key_env: str | None = Field(default=None, pattern=r'^[A-Z][A-Z0-9_]{0,79}$')
    key_parameter: str = Field(default='ServiceKey', pattern=r'^[A-Za-z][A-Za-z0-9_]{0,39}$')
    page_parameter: str = Field(default='pageNo', pattern=r'^[A-Za-z][A-Za-z0-9_]{0,39}$')
    size_parameter: str = Field(default='numOfRows', pattern=r'^[A-Za-z][A-Za-z0-9_]{0,39}$')
    page_size: int = Field(default=100, ge=1, le=1000, strict=True)
    max_pages: int = Field(default=10, ge=1, le=100, strict=True)
    max_response_bytes: int = Field(default=4*1024*1024, ge=1, le=MAX_RAW_BYTES, strict=True)
    max_run_bytes: int = Field(default=64*1024*1024, ge=1, le=256*1024*1024, strict=True)
    item_path: list[str] | None = Field(default=None, max_length=8)
    total_path: list[str] | None = Field(default=None, max_length=8)
    success_path: list[str] | None = Field(default=None, max_length=8)
    success_value: str = '00'
    file_kind: Literal['pdf', 'pptx', 'csv', 'text', 'image'] | None = None
    attempts: int = Field(default=3, ge=1, le=3, strict=True)

    _url = field_validator('endpoint')(safe_endpoint)

    @model_validator(mode='after')
    def valid_contract(self):
        names = [self.key_parameter, self.page_parameter, self.size_parameter]
        if len({x.lower() for x in names}) != 3:
            raise ValueError('Authentication and paging parameter names must be distinct.')
        for key, value in self.params.items():
            if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,79}', key) or len(value) > 1000
                    or key.lower() in SECRET_FIELDS | {x.lower() for x in names}):
                raise ValueError('Reserved/secret/invalid parameter.')
            if any(ord(c) < 32 for c in value):
                raise ValueError('Invalid parameter text.')
        endpoint_keys = {k.lower() for k, _ in parse_qsl(urlsplit(self.endpoint).query, keep_blank_values=True)}
        if endpoint_keys & {x.lower() for x in names}:
            raise ValueError('Put paging/authentication in dedicated fields, not the endpoint.')
        if endpoint_keys & {key.lower() for key in self.params}:
            raise ValueError('Specify each query parameter in either endpoint or params, not both.')
        if self.mode == 'json_pages':
            if self.item_path is None or self.file_kind is not None or self.source.expected_sha256:
                raise ValueError('JSON pages require an explicit item_path and page-specific hashes.')
        elif self.file_kind is None or self.item_path is not None or self.total_path is not None:
            raise ValueError('File download requires file_kind, without paging response paths.')
        if self.source.reuse_review == 'prohibited' or self.source.logistics_applicability == 'out_of_scope':
            raise ValueError('Excluded sources must not be collected by this plan.')
        return self


def _file_signature(payload: bytes, kind: str) -> None:
    head = payload.lstrip()[:256].lower()
    if head.startswith((b'<!doctype html', b'<html', b'<?xml')):
        raise failure('PUBLIC_FILE_IS_ERROR_PAGE', 502)
    valid = {'pdf': payload.startswith(b'%PDF-'),
             'pptx': payload.startswith(b'PK\x03\x04'),
             'image': payload.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff'))}
    if kind in valid and not valid[kind]:
        raise failure('PUBLIC_FILE_TYPE_MISMATCH', 502)
    if kind in ('csv', 'text') and b'\x00' in payload:
        raise failure('PUBLIC_FILE_TYPE_MISMATCH', 502)


def _get(client, plan, params, key, resolver, sleep, on_request, on_response):
    resolver(urlsplit(plan.endpoint).hostname)
    # HTTPX replaces the URL query whenever params is supplied, even for {}.
    # Retain the provider's attachment IDs and filters alongside paging/auth.
    query = parse_qsl(urlsplit(plan.endpoint).query, keep_blank_values=True) + list(params.items())
    for attempt in range(plan.attempts):
        try:
            on_request()
            with client.stream('GET', plan.endpoint, params=query, follow_redirects=False,
                               timeout=20.0, headers={'Accept-Encoding': 'identity'}) as response:
                status = response.status_code
                on_response(status)
                if status in (429, 500, 502, 503, 504) and attempt + 1 < plan.attempts:
                    retry_after = response.headers.get('Retry-After', '')
                    delay = min(float(retry_after), 30.0) if re.fullmatch(r'\d{1,6}', retry_after) else min(2**attempt, 8)
                    sleep(delay)
                    continue
                if status != 200:
                    raise failure('PUBLIC_HTTP_REJECTED', 502)
                parts, size = [], 0
                for part in response.iter_bytes(chunk_size=65536):
                    size += len(part)
                    if size > plan.max_response_bytes:
                        raise failure('PUBLIC_RESPONSE_TOO_LARGE', 502)
                    parts.append(part)
                payload = b''.join(parts)
                if not payload:
                    raise failure('PUBLIC_EMPTY_RESPONSE', 502)
                # Do not archive an API response that echoes the authentication key.
                if key and (key.encode() in payload or key in unquote(payload.decode('utf-8', errors='ignore'))):
                    raise failure('PUBLIC_RESPONSE_CONTAINS_SECRET', 502)
                return payload
        except (httpx.TimeoutException, httpx.TransportError):
            if attempt + 1 == plan.attempts:
                raise failure('PUBLIC_NETWORK_FAILED', 503) from None
            sleep(min(2**attempt, 8))
    raise failure('PUBLIC_NETWORK_FAILED', 503)


def collect(plan: CollectionPlan, archive_dir: Path | str, *, client=None,
            resolver=resolve_public, sleep=time.sleep, environ=None) -> dict:
    """Fetch bounded pages/files; never treat a truncated run as complete.

    A successful terminal empty page or checked total is required. API records
    and attachment links remain raw until a separate extraction/review handoff.
    """
    env = os.environ if environ is None else environ
    key = env.get(plan.key_env) if plan.key_env else None
    if plan.key_env and (not key or len(key) > 4096 or any(ord(c) <= 32 for c in key)):
        raise failure('PUBLIC_API_KEY_MISSING')
    root = Path(archive_dir)
    if root.is_symlink() or any(p.is_symlink() for p in root.parents):
        raise failure('UNSAFE_ASSET_PATH')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    owns = client is None
    if owns:
        client = httpx.Client(trust_env=False, follow_redirects=False)
    report = {'source_id': plan.source.source_id, 'usage': plan.source.usage,
        'mode': plan.mode, 'status': 'running', 'pages': [], 'records': 0,
        'downloaded_bytes': 0, 'http_attempt_count': 0, 'http_status_codes': [],
        'api_called': False, 'db_ingested': False,
        'generation_ready': False, 'started_at': datetime.now(timezone.utc).isoformat()}
    seen, seen_records, total = set(), set(), None
    def on_request():
        # Local attempts include retries/connection failures, not confirmed
        # receipt or billable calls at the provider. File GETs are not API calls.
        report['http_attempt_count'] += 1
        report['api_called'] = plan.mode == 'json_pages'
    def on_response(status):
        # Numeric status only: never retain auth-bearing URLs, headers or error bodies.
        report['http_status_codes'].append(status)
    try:
        for page in range(1, (plan.max_pages if plan.mode == 'json_pages' else 1) + 1):
            params = dict(plan.params)
            if key:
                params[plan.key_parameter] = key
            if plan.mode == 'json_pages':
                params.update({plan.page_parameter: str(page), plan.size_parameter: str(plan.page_size)})
            payload = _get(client, plan, params, key, resolver, sleep, on_request, on_response)
            report['downloaded_bytes'] += len(payload)
            if report['downloaded_bytes'] > plan.max_run_bytes:
                raise failure('PUBLIC_RUN_SIZE_LIMIT')
            sha = hashlib.sha256(payload).hexdigest()
            complete, count = True, 0
            if plan.mode == 'json_pages':
                body = strict_json(payload)
                if key and key in json.dumps(body, ensure_ascii=False):
                    raise failure('PUBLIC_RESPONSE_CONTAINS_SECRET', 502)
                if plan.success_path is not None and str(at_path(body, plan.success_path)) != plan.success_value:
                    raise failure('PUBLIC_PROVIDER_ERROR', 502)
                items = at_path(body, plan.item_path)
                if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
                    raise failure('PUBLIC_RESPONSE_SCHEMA_MISMATCH', 502)
                count = len(items)
                if count > plan.page_size:
                    raise failure('PUBLIC_PAGE_SIZE_MISMATCH', 502)
                # Hash only items, so a server changing the page number but
                # repeating the actual records cannot defeat loop detection.
                item_hash = hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                if count and item_hash in seen:
                    raise failure('PUBLIC_REPEATED_PAGE', 502)
                seen.add(item_hash)
                record_hashes = [hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest() for item in items]
                if len(set(record_hashes)) != len(record_hashes) or seen_records.intersection(record_hashes):
                    raise failure('PUBLIC_DUPLICATE_RECORD', 502)
                seen_records.update(record_hashes)
                proposed_count = report['records'] + count
                if plan.total_path is not None:
                    got = at_path(body, plan.total_path)
                    if type(got) is not int or got < 0 or (total is not None and total != got):
                        raise failure('PUBLIC_TOTAL_CHANGED_OR_INVALID', 502)
                    total = got
                    if proposed_count > total or (not count and proposed_count != total):
                        raise failure('PUBLIC_TOTAL_MISMATCH', 502)
                    complete = proposed_count == total
                else:
                    complete = count == 0
            else:
                _file_signature(payload, plan.file_kind)
            # Reuse the immutable, content-addressed staging contract.
            with tempfile.NamedTemporaryFile(dir=root, prefix='.download-', delete=False) as temporary:
                temporary.write(payload)
                temporary_path = Path(temporary.name)
            try:
                staged = stage_public_source(plan.source, temporary_path, root)
            finally:
                temporary_path.unlink(missing_ok=True)
            report['records'] += count
            report['pages'].append({'page': page, 'records': count,
                'raw_sha256': sha, 'manifest_filename': staged['manifest_filename']})
            if complete:
                report['status'] = 'complete'
                break
        if report['status'] != 'complete':
            report['status'] = 'partial'
            report['reason'] = 'PAGE_LIMIT_REACHED'
    except DomainError as exc:
        report['status'] = 'failed'
        report['error_code'] = exc.code
    finally:
        if owns:
            client.close()
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    name = f'collection-{plan.source.source_id}-{uuid.uuid4().hex}.json'
    _create_once(root / name, json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2).encode())
    return {**report, 'receipt_filename': name}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='공식 공개자료 GET 수집; DB 적재/LLM 전송 없음')
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--archive-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.plan.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise failure('PUBLIC_PLAN_TOO_LARGE')
        plan = CollectionPlan.model_validate(strict_json(raw))
        result = collect(plan, args.archive_dir)
    except (OSError, ValueError, DomainError):
        parser.exit(2, '수집 설정 또는 보관 경로 확인 필요. 인증키·원문은 출력하지 않습니다.\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result['status'] != 'complete':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
