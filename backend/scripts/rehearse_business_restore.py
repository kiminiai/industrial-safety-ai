"""Restore a current private backup into a NEW local MySQL database and verify it.

Never selects the clone as the running DB, resets an existing DB, drops a DB,
restarts services, sends messages, or exposes credentials in arguments/results.
This verifies business records; login/session DB and OS reboot are separate.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app import tbm_schema, field_observations
from app.assessment_export import build_assessment_xlsx
from app.db import Database
from app.migration import backup_snapshot, restore_snapshot
from app.models import SiteInput
from app.repository import Repository
from app.tbm_export import build_tbm_pptx
from app.tbm_repository import TBMRepository
from scripts.check_tbm_download import checked_pages
from scripts.provision_login_database import root_url
from scripts.store import Settings
from scripts.team_ops import inspect_backup, load_verified_backup, write_backup


class ExistingTarget(ValueError):
    """Safe, actionable CLI error without including private connection details."""


def validate_target(name, protected):
    if not re.fullmatch(r'risk_restore_[a-z0-9_]{1,40}', name):
        raise ValueError('Use a new risk_restore_ database name')
    if name.casefold() in {value.casefold() for value in protected if value}:
        raise ValueError('The restore target must differ from every active database')


def require_new_database(engine, name):
    with engine.connect() as connection:
        if connection.execute(text('SELECT SCHEMA_NAME FROM information_schema.SCHEMATA '
                                   'WHERE SCHEMA_NAME = :name'), {'name': name}).first():
            raise ExistingTarget('Existing database is never a rehearsal target')


def private_runtime(path):
    path = path.resolve(strict=True)
    if not path.is_dir() or any((parent / '.git').exists() for parent in (path, *path.parents)):
        raise ValueError('Use the existing private runtime outside Git')
    return path


def zip_members(payload):
    with ZipFile(BytesIO(payload)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def verify_restored_data(target, backup, output):
    """Copy all rows; inspect bounded representative exports, never invent samples."""
    counts = inspect_backup(backup)
    target.initialize()
    if 'tbm_preparations' in counts:
        tbm_schema.initialize(target)
    if 'field_observations' in counts:
        field_observations.initialize(target)
    copied = restore_snapshot(target, backup)
    restored = backup_snapshot(target)
    if restored['hashes'] != backup['hashes']:
        raise ValueError('Restored table hashes differ')
    if restore_snapshot(target, backup)['mode'] != 'already_identical':
        raise ValueError('Repeated restore must leave identical data unchanged')
    repo, tbm = Repository(target), TBMRepository(target)
    assessments, presentations = [], []
    # Representative newest two saved revisions, rather than all files or a
    # misleading claim that missing document types have been successfully tested.
    rows = sorted(backup['tables']['assessment_revisions'], key=lambda r: (r['created_at'], r['assessment_id'], r['version']), reverse=True)
    saved = [row for row in rows if json.loads(row['snapshot_json'])['document_state'] == 'saved']
    for index, row in enumerate(saved[:2], 1):
        original = json.loads(row['snapshot_json'])
        document = repo.revision(row['assessment_id'], row['version'])
        if document != original:
            raise ValueError('Restored assessment revision differs')
        payload = build_assessment_xlsx(document)
        if zip_members(payload) != zip_members(build_assessment_xlsx(original)):
            raise ValueError('Restored assessment export differs from backup')
        file = output / f'assessment-{index}.xlsx'
        with file.open('xb') as stream:
            stream.write(payload)
        assessments.append({'assessment_id': row['assessment_id'], 'version': row['version'],
                            'xlsx_content_verified': True})
    rows = sorted(backup['tables'].get('tbm_preparation_revisions', []),
                  key=lambda r: (r['created_at'], r['tbm_id'], r['version']), reverse=True)
    exportable = [row for row in rows if json.loads(row['snapshot_json']).get('education')]
    for index, row in enumerate(exportable[:2], 1):
        original = json.loads(row['snapshot_json'])
        document = tbm.get(row['tbm_id'], row['version'])
        if document != original:
            raise ValueError('Restored TBM revision differs')
        file = output / f'tbm-{index}.pptx'
        with file.open('xb') as stream:
            stream.write(build_tbm_pptx(document))
        presentations.append({'tbm_id': row['tbm_id'], 'version': row['version'],
                              'pages': checked_pages(file, original), 'content_and_provenance_verified': True})
    retries = [row for row in backup['tables']['idempotency_keys']
               if row['scope'] == 'site:create' and row['response_json'] is not None]
    if retries:
        request = retries[-1]
        original = json.loads(request['response_json'])
        replay = repo.create_site(SiteInput(name=original['name'], location=original['location']), request['key'])
        if replay != original:
            raise ValueError('Restored site retry returned another record')
    if backup_snapshot(target)['hashes'] != backup['hashes']:
        raise ValueError('Read/export/retry verification changed restored business rows')
    return {'copied_rows': copied['written'], 'table_counts': counts, 'all_table_hashes_match': True,
            'identical_restore_is_noop': True, 'site_retry': 'verified' if retries else 'no_sample',
            'assessment_exportable_revisions': len(saved), 'assessment_exports': assessments,
            'tbm_exportable_revisions': len(exportable), 'tbm_exports': presentations,
            'exports_are_representative_samples': True, 'restored_rows_unchanged_after_checks': True}


def run(args):
    runtime = private_runtime(args.runtime_dir)
    config_path = runtime / 'store.json'
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    private = json.loads((runtime / 'private-config.json').read_text(encoding='utf-8-sig'))
    cfg = Settings(config_path)
    auth_db = make_url(private['auth_database_url']).database if private.get('auth_database_url') else None
    validate_target(args.database, (cfg.db_name, auth_db))
    admin_url = root_url(private, config, args.root_env_file)
    engine = create_engine(admin_url, hide_parameters=True)
    source, target, output = None, None, None
    phase = 'preflight'
    try:
        require_new_database(engine, args.database)
        parent = runtime / 'recovery-checks'
        if parent.exists() and parent.resolve().parent != runtime:
            raise ValueError('Rehearsal folder must stay inside the private runtime')
        parent.mkdir(exist_ok=True)
        candidate_output = parent / args.database
        candidate_output.mkdir(exist_ok=False)
        output = candidate_output
        protected_files = [runtime / name for name in ('store.json', 'private-config.json', 'runtime-paths.json', 'team-server.json')]
        config_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected_files}
        source = Database(cfg.db_url)
        phase = 'backup'
        saved = write_backup(source, config_path)
        backup, _ = load_verified_backup(Path(saved['backup_file']))
        phase = 'create_new_database'
        # Name is validated above; CREATE without IF NOT EXISTS rejects races.
        with engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE `{args.database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin')
        target = Database(admin_url.set(database=args.database))
        phase = 'restore_and_exports'
        checks = verify_restored_data(target, backup, output)
        unchanged = backup_snapshot(source)['hashes'] == backup['hashes']
        config_unchanged = all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in config_hashes.items())
        if not config_unchanged:
            raise ValueError('Runtime configuration changed during rehearsal')
        report = {'completed': True, 'checked_at_utc': datetime.now(timezone.utc).isoformat(),
                  'target_database': args.database, 'backup_file': saved['backup_file'],
                  'restore_tested': True, 'source_business_rows_unchanged': unchanged,
                  'runtime_config_unchanged': True, 'active_database_switched': False,
                  'login_database_tested': False, 'model_inference_tested': False,
                  'os_reboot_tested': False, 'test_database_retained': True,
                  'uploaded': False, 'credentials_printed': False, **checks}
        # A concurrent teammate write is reported honestly; never overwrite it.
        if not unchanged:
            report['source_change_note'] = 'Source changed during read-only rehearsal; investigate concurrent activity'
        with (output / 'verification.json').open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
        return report
    except Exception:
        if output is not None:
            failure = {'completed': False, 'phase': phase, 'target_database': args.database,
                       'target_may_be_partial': phase in ('create_new_database', 'restore_and_exports'),
                       'existing_databases_not_reset': True, 'private_details_redacted': True}
            with (output / 'failure.json').open('x', encoding='utf-8') as stream:
                json.dump(failure, stream, indent=2)
        raise
    finally:
        if target is not None: target.close()
        if source is not None: source.close()
        engine.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', required=True, type=Path)
    parser.add_argument('--database', required=True)
    parser.add_argument('--root-env-file', type=Path, help='Existing local MySQL admin env file; no secrets in arguments')
    args = parser.parse_args(argv)
    try:
        report = run(args)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report['source_business_rows_unchanged'] else 2
    except Exception as exc:
        print(json.dumps({'completed': False, 'private_details_redacted': True,
                          'error_code': 'TARGET_ALREADY_EXISTS' if isinstance(exc, ExistingTarget) else 'RESTORE_REHEARSAL_FAILED',
                          'message': 'Restore rehearsal failed; inspect the private recovery-checks folder'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
