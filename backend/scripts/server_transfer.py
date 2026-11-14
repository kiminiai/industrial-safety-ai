"""Export and inspect a private DB/search transfer; never restore or change a service."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4
import zipfile

from sqlalchemy.exc import SQLAlchemyError
from app.analysis_search import FIELDS, normalized
from app.corpus_snapshot import MAX_CORPUS_BYTES, parse_corpus_snapshot
from app.db import Database
from app.errors import DomainError
from app.migration import backup_snapshot, canonical
from scripts.store import Settings
from scripts.team_ops import MAX_BACKUP_BYTES, inspect_backup

FORMAT = 'safemate-server-transfer-v1'
LIMITS = {'database.json': MAX_BACKUP_BYTES, 'risk_documents.jsonl': MAX_CORPUS_BYTES,
          'access-database.json': 64 * 1024 * 1024, 'manifest.json': 65536}


def validate_pair(backup, documents, source_sha):
    """Match every original source row and grouped search document without inference."""
    if not isinstance(source_sha, str) or not re.fullmatch('[0-9a-f]{64}', source_sha):
        raise ValueError('Missing source fingerprint')
    tables = backup['tables']
    sources = [r for r in tables['source_documents'] if r['sha256'] == source_sha]
    if len(sources) != 1:
        raise ValueError('The configured source is not in this backup')
    source = sources[0]
    rows = [r for r in tables['source_records'] if r['document_id'] == source['document_id']]
    indexed = {r['source_row']: r for r in rows}
    if len(indexed) != len(rows) or len(rows) != source['record_count']:
        raise ValueError('Source record count differs')
    consumed, ids, contents = set(), set(), set()
    for doc in documents:
        doc_id, meta = doc['document_id'], doc['metadata']
        if (not isinstance(doc_id, str) or not re.fullmatch(r'DOC-[0-9]{5,}', doc_id)
                or doc_id in ids or not isinstance(meta, dict)
                or set(meta) != set(FIELDS) | {'source_type'}
                or meta['source_type'] != 'company_risk_assessment'
                or any(v is not None and not isinstance(v, str) for v in meta.values())
                or not meta['work_step'] or not meta['risk_factor']):
            raise ValueError('Search document structure differs')
        content = tuple(meta[k] for k in FIELDS)
        refs = doc['source_records']
        if (content in contents or not isinstance(refs, list) or not refs
                or type(doc['source_count']) is not int or doc['source_count'] != len(refs)
                or doc['source_ids'] != [r['source_id'] for r in refs]
                or doc['search_text_work'] != f"작업 단계: {meta['work_step']}"
                or doc['search_text_work_risk'] != f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}"):
            raise ValueError('Search grouping or text differs')
        ids.add(doc_id)
        contents.add(content)
        for ref in refs:
            rowno = ref['source_row']
            if type(rowno) is not int or rowno in consumed or rowno not in indexed:
                raise ValueError('Source row missing or duplicated')
            row = indexed[rowno]
            raw = json.loads(row['raw_json'])
            if (normalized(row['management_id']) != ref['source_id']
                    or normalized(raw['관리번호']) != ref['source_id']
                    or any(normalized(raw[column]) != meta[key] for key, column in FIELDS.items())):
                raise ValueError('Search content does not match original source')
            consumed.add(rowno)
    if consumed != set(indexed):
        raise ValueError('Search corpus is incomplete')
    return {'document_count': len(documents), 'source_record_count': len(rows)}


def private_folder(path):
    path = Path(path).resolve()
    if any((p / '.git').exists() for p in (path, *path.parents)):
        raise ValueError('Private transfers must stay outside Git')
    path.mkdir(parents=True, exist_ok=True)
    return path


def _inspect_payloads(payloads, source_sha):
    backup = json.loads(payloads['database.json'])
    counts = inspect_backup(backup)
    documents, corpus_sha = parse_corpus_snapshot(payloads['risk_documents.jsonl'])
    result = {'table_counts': counts, 'corpus_sha256': corpus_sha,
              **validate_pair(backup, documents, source_sha)}
    if 'access-database.json' in payloads:
        from app.access_backup import validate
        tables = validate(json.loads(payloads['access-database.json']))
        result['access_table_counts'] = {name: len(rows) for name, rows in tables.items()}
    return result


def export_bundle(db, *, corpus, source_sha, output_dir, access_store=None):
    folder = private_folder(output_dir)
    corpus = Path(corpus)
    if corpus.is_symlink() or not corpus.is_file():
        raise ValueError('Search corpus must be a regular file')
    with corpus.open('rb') as stream:
        corpus_bytes = stream.read(MAX_CORPUS_BYTES + 1)
    parse_corpus_snapshot(corpus_bytes)
    db.check_ready(deep=True)
    payloads = {'database.json': canonical(backup_snapshot(db)).encode('utf-8'),
                'risk_documents.jsonl': corpus_bytes}
    if access_store is not None:
        from app.access_backup import snapshot
        payloads['access-database.json'] = canonical(snapshot(access_store)).encode('utf-8')
    if any(len(data) > LIMITS[name] for name, data in payloads.items()):
        raise ValueError('Private transfer exceeds its size limit')
    details = _inspect_payloads(payloads, source_sha)
    stamp = datetime.now(timezone.utc)
    manifest = {'format': FORMAT, 'created_at': stamp.isoformat(), 'source_sha256': source_sha,
                'files': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                          for name, data in payloads.items()}, **details}
    name = 'safemate-transfer-' + stamp.strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:12] + '.zip'
    path = folder / name
    # Exclusive creation: an earlier backup is never overwritten.
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
                for entry, data in payloads.items():
                    archive.writestr(entry, data)
                archive.writestr('manifest.json', canonical(manifest).encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        return {'bundle_file': str(path), **verify_bundle(path)}
    except Exception:
        path.unlink(missing_ok=True)
        raise


def verify_bundle(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > sum(LIMITS.values()) + 65536:
        raise ValueError('Private transfer is missing or oversized')
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        required = {'database.json', 'risk_documents.jsonl', 'manifest.json'}
        if len(names) != len(entries) or names not in (required, required | {'access-database.json'}):
            raise ValueError('Unexpected or duplicate archive entries')
        payloads = {}
        for entry in entries:
            if entry.file_size > LIMITS[entry.filename] or entry.flag_bits & 1:
                raise ValueError('Unsupported archive entry')
            with archive.open(entry) as stream:
                data = stream.read(LIMITS[entry.filename] + 1)
            if len(data) != entry.file_size:
                raise ValueError('Invalid archive entry size')
            payloads[entry.filename] = data
    manifest = json.loads(payloads.pop('manifest.json'))
    if (not isinstance(manifest, dict) or manifest.get('format') != FORMAT
            or not isinstance(manifest.get('files'), dict) or set(manifest['files']) != set(payloads)):
        raise ValueError('Unsupported transfer manifest')
    for name, data in payloads.items():
        item = manifest['files'][name]
        if (not isinstance(item, dict) or type(item.get('bytes')) is not int
                or item['bytes'] != len(data) or item.get('sha256') != hashlib.sha256(data).hexdigest()):
            raise ValueError('Transfer file checksum differs')
    details = _inspect_payloads(payloads, manifest.get('source_sha256'))
    if any(manifest.get(k) != v for k, v in details.items()):
        raise ValueError('Manifest does not describe the transferred data')
    with path.open('rb') as stream:
        bundle_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'verified': True, 'bundle_sha256': bundle_sha, **details,
            'contains_private_data': True, 'database_written': False, 'restored': False,
            'model_inference_tested': False, 'live_workflow_tested': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('export')
    export.add_argument('--config', required=True, type=Path)
    verify = commands.add_parser('verify')
    verify.add_argument('--bundle', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'verify':
            result = verify_bundle(args.bundle)
        else:
            cfg = Settings(args.config)
            if cfg.mode != 'prepared':
                raise ValueError('Export the original prepared data, not a demonstration configuration')
            db, access = Database(cfg.db_url), None
            try:
                private = json.loads((cfg.folder / 'private-config.json').read_text(encoding='utf-8-sig'))
                if private.get('auth_database_url'):
                    from app.access_store import AccessStore
                    access = AccessStore(private['auth_database_url'])
                result = export_bundle(db, corpus=cfg.corpus, source_sha=cfg.source,
                                       output_dir=cfg.folder / 'transfers', access_store=access)
            finally:
                db.close()
                if access is not None:
                    access.engine.dispose()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, DomainError,
            SQLAlchemyError, zipfile.BadZipFile, RuntimeError):
        print(json.dumps({'completed': False, 'command': args.command, 'private_details_redacted': True}))
        return 2


if __name__ == '__main__':
    sys.exit(main())
