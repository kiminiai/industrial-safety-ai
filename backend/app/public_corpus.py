"""Reviewed public excerpts -> existing MySQL v2 source/chunk tables.

Preserves enterprise data/schema and never pretends a guide is a historical
assessment. Excerpt extraction and applicability decisions belong to the analyst.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select, insert, func
from .db import acquire_operation_lock, now
from .errors import DomainError
from .public_sources import PublicSource, Purpose, MAX_RAW_BYTES
from . import tables as t

SHEETS = {u: f'public-excerpts-v1:{u}' for u in ('common', 'risk_assessment', 'tbm')}
SCOPE = 'public_reviewed_local_reference'
MAX_HANDOFF_BYTES = 20 * 1024 * 1024


def fail(code, status=422):
    return DomainError(code, '공공자료 정제본·출처·검토 상태를 확인하세요.', status)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value: str):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def checked_text(value):
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ValueError('Invalid Unicode.') from None
    if '\x00' in value or not value.strip():
        raise ValueError('Blank/NUL text is not accepted.')
    return value  # Preserve the extracted text, including spaces and line breaks.


class PublicExcerpt(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    excerpt_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$')
    locator: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=10000)
    work_tags: list[str] = Field(default_factory=list, max_length=20)
    _text = field_validator('locator', 'text')(checked_text)

    @field_validator('work_tags')
    @classmethod
    def tags(cls, values):
        if len(set(values)) != len(values) or any(len(v) > 100 for v in values):
            raise ValueError('Tags must be unique and bounded.')
        return [checked_text(v) for v in values]


class PublicHandoff(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    format_version: Literal['public-excerpts-v1'] = 'public-excerpts-v1'
    source: PublicSource
    raw_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    extraction_version: str = Field(min_length=1, max_length=100)
    reviewed_by: str = Field(min_length=1, max_length=100)
    excerpts: list[PublicExcerpt] = Field(min_length=1, max_length=1000)
    _labels = field_validator('extraction_version', 'reviewed_by')(checked_text)

    @model_validator(mode='after')
    def reviewed(self):
        allowed = any(self.source.routing(p)['decision'] == 'extract_after_staging'
                      for p in ('risk_assessment', 'tbm'))
        if not allowed:
            raise ValueError('Only reviewed applicable excerpts can enter the generation corpus.')
        if self.source.expected_sha256 and self.source.expected_sha256 != self.raw_sha256:
            raise ValueError('Raw hash does not match the source manifest.')
        if len({e.excerpt_id for e in self.excerpts}) != len(self.excerpts):
            raise ValueError('Duplicate excerpt IDs.')
        if len(canonical(self.model_dump()).encode('utf-8')) > MAX_HANDOFF_BYTES:
            raise ValueError('Handoff exceeds 20MiB.')
        return self


def verify_raw(handoff: PublicHandoff, archive_dir: Path | str) -> None:
    root = Path(archive_dir)
    path = root / f'{handoff.raw_sha256}.bin'
    if any(p.is_symlink() for p in (path, root, *root.parents)) or not path.is_file():
        raise fail('PUBLIC_RAW_NOT_STAGED')
    total, sha = 0, hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(65536):
            total += len(block)
            if total > MAX_RAW_BYTES:
                raise fail('PUBLIC_RAW_TOO_LARGE')
            sha.update(block)
    if not total or sha.hexdigest() != handoff.raw_sha256:
        raise fail('PUBLIC_RAW_HASH_MISMATCH')


def ingest_public(db, handoff: PublicHandoff, archive_dir: Path | str) -> dict:
    """Atomically import an immutable extraction version; no schema DDL here."""
    verify_raw(handoff, archive_dir)
    bundle = handoff.model_dump()
    bundle_hash = digest(canonical(bundle))
    document_id = 'pubdoc_' + bundle_hash
    records, chunks = [], []
    for ordinal, excerpt in enumerate(handoff.excerpts, start=2):
        record_id = 'pubrec_' + digest(document_id + '|' + excerpt.excerpt_id)
        chunk_id = 'pubchk_' + digest(record_id)
        raw = canonical({**{k: v for k, v in bundle.items() if k != 'excerpts'},
                         'excerpt': excerpt.model_dump()})
        records.append(dict(record_id=record_id, document_id=document_id, source_row=ordinal,
            management_id=excerpt.excerpt_id, raw_json=raw, content_sha256=digest(raw)))
        chunks.append(dict(chunk_id=chunk_id, record_id=record_id, document_id=document_id,
                           text=excerpt.text, source_row=ordinal))
    with db.session(write=True) as session:
        acquire_operation_lock(session, 'public:' + bundle_hash)
        old = session.execute(select(t.source_documents).where(t.source_documents.c.sha256 == bundle_hash)).fetchone()
        if old:
            stored = [dict(r) for r in session.execute(select(t.source_records)
                      .where(t.source_records.c.document_id == document_id).order_by(t.source_records.c.source_row))]
            stored_chunks = [dict(r) for r in session.execute(select(t.document_chunks)
                      .where(t.document_chunks.c.document_id == document_id).order_by(t.document_chunks.c.source_row))]
            if (old['document_id'] != document_id or old['sheet_name'] != SHEETS[handoff.source.usage]
                    or old['usage_scope'] != SCOPE or old['record_count'] != len(records)
                    or old['source_name'] != handoff.source.title or stored != records or stored_chunks != chunks):
                raise fail('PUBLIC_SNAPSHOT_CONFLICT', 409)
            inserted = 0
        else:
            session.execute(insert(t.source_documents).values(document_id=document_id,
                source_name=handoff.source.title, sheet_name=SHEETS[handoff.source.usage],
                sha256=bundle_hash, imported_at=now(), record_count=len(records), usage_scope=SCOPE))
            for start in range(0, len(records), 100):
                session.executemany(insert(t.source_records), records[start:start+100])
                session.executemany(insert(t.document_chunks), chunks[start:start+100])
            inserted = len(records)
    return {'document_id': document_id, 'handoff_sha256': bundle_hash,
        'raw_sha256': handoff.raw_sha256, 'inserted': inserted,
        'skipped': len(records) - inserted, 'chunk_ids': [c['chunk_id'] for c in chunks],
        'usage': handoff.source.usage, 'db_ingested': True,
        'storage': 'sqlite_offline_test' if db.is_test else 'mysql',
        'search_indexed': False, 'safety_validated': False}


def ensure_source_purpose(evidence: list[dict], purpose: Purpose) -> None:
    """Defense in depth before the model: storage/selection is not authorization."""
    if purpose not in ('risk_assessment', 'tbm'):
        raise fail('PUBLIC_PURPOSE_INVALID')
    allowed = {SHEETS['common'], SHEETS[purpose]}
    for item in evidence:
        sheet = item.get('sheet_name', '')
        public = item.get('usage_scope') == SCOPE or sheet.startswith('public-excerpts-')
        if public and (sheet not in allowed or item.get('usage_scope') != SCOPE):
            raise fail('PUBLIC_PURPOSE_MISMATCH', 422)


def _query():
    return select(t.document_chunks, t.source_records.c.raw_json, t.source_records.c.content_sha256,
                  t.source_documents.c.usage_scope, t.source_documents.c.sheet_name).select_from(
        t.document_chunks.join(t.source_records, t.document_chunks.c.record_id == t.source_records.c.record_id)
        .join(t.source_documents, t.document_chunks.c.document_id == t.source_documents.c.document_id))


def _view(row):
    if digest(row['raw_json']) != row['content_sha256']:
        raise fail('PUBLIC_SOURCE_INTEGRITY', 503)
    try:
        raw = json.loads(row['raw_json'])
        source = PublicSource.model_validate(raw['source'])
        excerpt = PublicExcerpt.model_validate(raw['excerpt'])
        if excerpt.text != row['text'] or row['sheet_name'] != SHEETS[source.usage]:
            raise ValueError('Stored excerpt mismatch.')
    except (ValueError, KeyError, TypeError):
        raise fail('PUBLIC_SOURCE_INTEGRITY', 503) from None
    return {'chunk_id': row['chunk_id'], 'document_id': row['document_id'],
        'text': excerpt.text, 'work_tags': excerpt.work_tags, 'locator': excerpt.locator,
        'source_id': source.source_id, 'title': source.title, 'publisher': source.publisher,
        'source_url': source.source_url, 'license_url': source.license_url,
        'reuse_basis': source.reuse_basis, 'usage': source.usage,
        'raw_sha256': raw['raw_sha256'], 'extraction_version': raw['extraction_version'],
        'kind': 'reviewed_reference_not_current_site_fact'}


def list_public(db, purpose: Purpose, *, limit=20, offset=0) -> dict:
    if purpose not in ('risk_assessment', 'tbm') or type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 100000:
        raise fail('PUBLIC_QUERY_INVALID')
    where = (t.source_documents.c.sheet_name.in_([SHEETS['common'], SHEETS[purpose]]),
             t.source_documents.c.usage_scope == SCOPE)
    query = _query().where(*where).order_by(t.document_chunks.c.document_id, t.document_chunks.c.source_row)
    with db.session() as session:
        total = session.execute(select(func.count()).select_from(query.order_by(None).subquery())).scalar()
        items = [_view(r) for r in session.execute(query.limit(limit).offset(offset))]
    return {'purpose': purpose, 'total': total, 'items': items,
        'retrieval': 'purpose_filter_not_relevance_ranking',
        'notice': '참고자료 후보입니다. 작업 적합성·실제 현장 조치는 사람이 확인하세요.'}


def public_chunk(db, chunk_id: str, purpose: Purpose) -> dict:
    ensure_source_purpose([], purpose)
    with db.session() as session:
        row = session.execute(_query().where(t.document_chunks.c.chunk_id == chunk_id,
                           t.source_documents.c.usage_scope == SCOPE)).fetchone()
    if row is None:
        raise fail('PUBLIC_SOURCE_NOT_FOUND', 404)
    ensure_source_purpose([row], purpose)
    return _view(row)


def export_public_snapshot(db, purpose: Purpose, output_dir: Path | str) -> dict:
    """Export an analysis handoff, not an embedding index or relevance result."""
    ensure_source_purpose([], purpose)
    root = Path(output_dir)
    if root.is_symlink() or any(p.is_symlink() for p in root.parents):
        raise fail('UNSAFE_ASSET_PATH')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    query = _query().where(t.source_documents.c.sheet_name.in_([SHEETS['common'], SHEETS[purpose]]),
                           t.source_documents.c.usage_scope == SCOPE).order_by(t.document_chunks.c.chunk_id)
    lines, size = [], 0
    with db.session() as session:
        for row in session.execute(query.limit(50001)):
            if len(lines) >= 50000:
                raise fail('PUBLIC_EXPORT_LIMIT')
            item = _view(row)
            encoded = (canonical({'format_version': 'public-search-handoff-v1',
                                  'purpose': purpose, **item}) + '\n').encode('utf-8')
            size += len(encoded)
            if size > 64 * 1024 * 1024:
                raise fail('PUBLIC_EXPORT_LIMIT')
            lines.append(encoded)
    payload = b''.join(lines)
    sha = hashlib.sha256(payload).hexdigest()
    name = f'public-{purpose}-{sha}.jsonl'
    from .public_sources import _create_once
    _create_once(root / name, payload)
    manifest = {'file': name, 'sha256': sha, 'records': len(lines), 'bytes': size,
        'purpose': purpose, 'format_version': 'public-search-handoff-v1',
        'schema_version': t.SCHEMA_VERSION, 'embedding_generated': False,
        'search_indexed': False, 'ranking_changed': False,
        'notice': '분석 인계용 원문·출처 스냅샷입니다. 기존 기업 BM25 입력 형식과 다릅니다.'}
    _create_once(root / (name + '.manifest.json'), canonical(manifest).encode('utf-8'))
    return manifest


def install_public_routes(api, repo):
    """Install on the existing authenticated /api/v1 router, not the public app."""
    from fastapi import Query

    @api.get('/public-sources/chunks')
    def sources(purpose: Literal['risk_assessment', 'tbm'],
                limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        return list_public(repo.db, purpose, limit=limit, offset=offset)

    @api.get('/public-sources/chunks/{chunk_id}')
    def source(chunk_id: str, purpose: Literal['risk_assessment', 'tbm']):
        return public_chunk(repo.db, chunk_id, purpose)


def main():
    import argparse
    from sqlalchemy.exc import SQLAlchemyError
    from .db import Database, database_url_from_env
    from .public_acquisition import strict_json
    parser = argparse.ArgumentParser(description='검수된 공공 정제본을 MySQL 원문·근거 테이블에 적재')
    parser.add_argument('--handoff', type=Path)
    parser.add_argument('--export-purpose', choices=['risk_assessment', 'tbm'])
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--archive-dir', type=Path)
    args = parser.parse_args()
    db = None
    try:
        if args.export_purpose:
            if args.handoff or args.archive_dir or not args.output_dir:
                raise ValueError('Export needs only purpose/output-dir.')
            db = Database(database_url_from_env())
            db.check_ready(deep=True)
            result = export_public_snapshot(db, args.export_purpose, args.output_dir)
        else:
            if not args.handoff or not args.archive_dir or args.output_dir:
                raise ValueError('Import needs handoff/archive-dir.')
            with args.handoff.open('rb') as stream:
                payload = stream.read(MAX_HANDOFF_BYTES + 1)
            if len(payload) > MAX_HANDOFF_BYTES:
                raise fail('PUBLIC_HANDOFF_TOO_LARGE')
            handoff = PublicHandoff.model_validate(strict_json(payload))
            db = Database(database_url_from_env())
            db.check_ready(deep=True)
            result = ingest_public(db, handoff, args.archive_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, DomainError, RuntimeError, SQLAlchemyError, ModuleNotFoundError):
        parser.exit(2, '적재 실패: DB 설정·검수된 정제본·원본 해시를 확인하세요.\n')
    finally:
        if db is not None:
            db.close()


if __name__ == '__main__':
    main()
