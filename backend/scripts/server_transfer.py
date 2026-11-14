"""Transfer private DB/search snapshots; restore only to a separate empty staging DB."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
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


def _verified_bundle(path):
    path = Path(path)
    limit = sum(LIMITS.values()) + 65536
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError('Private transfer is missing or oversized')
    # Hash, inspect and restore the same bounded bytes, even if the path changes.
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Private transfer exceeds its size limit')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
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
    manifest_bytes = payloads.pop('manifest.json')
    manifest = json.loads(manifest_bytes)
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
    result = {'verified': True, 'bundle_sha256': hashlib.sha256(raw).hexdigest(), **details,
            'contains_private_data': True, 'database_written': False, 'restored': False,
            'model_inference_tested': False, 'live_workflow_tested': False}
    return result, {**payloads, 'manifest.json': manifest_bytes}


def verify_bundle(path):
    return _verified_bundle(path)[0]


def restore_staging(path, target, *, expected_sha, output_dir):
    """Restore verified business data to a fresh isolated DB; no service cutover."""
    if not isinstance(expected_sha, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha):
        raise ValueError('The separately confirmed transfer fingerprint is required')
    verified, payloads = _verified_bundle(path)
    if verified['bundle_sha256'] != expected_sha:
        raise ValueError('Transfer differs from the expected fingerprint')
    # A staging-specific name prevents targeting risk_app or another live database.
    if not target.is_test and (target.dialect != 'mysql' or not re.fullmatch(
            r'risk_stage_[A-Za-z0-9_]{1,53}', target.engine.url.database or '')):
        raise ValueError('Use a separate MySQL risk_stage_* database')
    from sqlalchemy import inspect
    inspector = inspect(target.engine)
    if inspector.get_table_names() or inspector.get_view_names():
        raise ValueError('Staging target must have no tables or views; no overwrite is supported')
    folder = private_folder(output_dir) / ('restore-' + uuid4().hex)
    folder.mkdir(exist_ok=False)

    def write_file(name, data):
        fd = os.open(folder / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

    phase, copied = 'write_verified_files', False
    try:
        for name, data in payloads.items():
            write_file(name, data)
            if (folder / name).read_bytes() != data:
                raise ValueError('Staged file differs after writing')
        backup = json.loads(payloads['database.json'])
        phase = 'initialize_empty_staging_schema'
        target.initialize()
        if '-tbm-v1' in backup['format']:
            from app.tbm_schema import initialize
            initialize(target)
        if 'field_observations' in backup['tables']:
            from app.field_observations import initialize
            initialize(target)
        phase = 'restore_business_transaction'
        from app.migration import restore_snapshot
        restored = restore_snapshot(target, backup)
        copied = True
        phase = 'verify_committed_rows'
        actual = backup_snapshot(target)
        inspect_backup(actual)
        if (any(actual['hashes'].get(name) != value for name, value in backup['hashes'].items())
                or any(rows for name, rows in actual['tables'].items() if name not in backup['tables'])):
            raise ValueError('Committed staging rows differ from the transfer')
        result = {**verified, 'restored': True, 'database_written': True,
                  'restore_mode': restored['mode'], 'target': 'isolated_staging_database',
                  'staging_folder': str(folder), 'corpus_file': str(folder / 'risk_documents.jsonl'),
                  'access_backup_staged': 'access-database.json' in payloads,
                  'access_database_restored': False, 'service_config_changed': False,
                  'current_records_merged': False, 'source_sha256': json.loads(payloads['manifest.json'])['source_sha256']}
        write_file('restore-result.json', canonical(result).encode('utf-8'))
        return result
    except Exception:
        # DDL is not transactional in MySQL. Keep the isolated target and files for
        # diagnosis, and never claim an all-or-nothing restore across files/DBs.
        failure = {'completed': False, 'phase': phase, 'business_restore_committed': copied,
                   'service_config_changed': False, 'private_details_redacted': True}
        try:
            write_file('restore-failure.json', canonical(failure).encode('utf-8'))
        except OSError:
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('export')
    export.add_argument('--config', required=True, type=Path)
    verify = commands.add_parser('verify')
    verify.add_argument('--bundle', required=True, type=Path)
    staging = commands.add_parser('restore-staging')
    staging.add_argument('--bundle', required=True, type=Path)
    staging.add_argument('--private-config', required=True, type=Path)
    staging.add_argument('--expected-bundle-sha256', required=True)
    staging.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'verify':
            result = verify_bundle(args.bundle)
        elif args.command == 'restore-staging':
            config_path = args.private_config.resolve(strict=True)
            if any((p / '.git').exists() for p in config_path.parents) or config_path.stat().st_size > 65536:
                raise ValueError('Keep bounded staging credentials outside Git')
            config = json.loads(config_path.read_text(encoding='utf-8-sig'))
            if set(config) != {'database_url'}:
                raise ValueError('Use a dedicated staging configuration containing only database_url')
            db = Database(config['database_url'])
            try:
                result = restore_staging(args.bundle, db, expected_sha=args.expected_bundle_sha256,
                                         output_dir=args.output_dir)
            finally:
                db.close()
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
