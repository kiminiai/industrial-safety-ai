"""Synthetic transfer restoration into isolated empty storage, never production."""
import hashlib
import json
from pathlib import Path
import pytest
from app.db import Database
from app.access_store import AccessStore
from app.access_backup import snapshot as access_snapshot
from app.migration import backup_snapshot
from scripts import server_transfer as transfer
from test_server_transfer import source, rewrite_archive


@pytest.fixture
def empty_target(tmp_path):
    target = Database('sqlite:///' + str(tmp_path / 'fresh.sqlite'), _test_sqlite=True)
    yield target
    target.close()


def exported(source):
    db, options = source
    result = transfer.export_bundle(db, **options)
    return result, dict(expected_sha=result['bundle_sha256'], output_dir=options['output_dir'] / 'staging')


def test_exact_restoration_of_saved_records_and_corpus_without_source_changes(source, empty_target):
    result, options = exported(source)
    before = backup_snapshot(source[0])
    restored = transfer.restore_staging(result['bundle_file'], empty_target, **options)
    assert restored['restored'] and restored['database_written']
    assert restored['table_counts']['assessments'] == 1
    assert backup_snapshot(empty_target) == before == backup_snapshot(source[0])
    assert Path(restored['corpus_file']).read_bytes() == source[1]['corpus'].read_bytes()
    receipt = json.loads((Path(restored['staging_folder']) / 'restore-result.json').read_text(encoding='utf-8'))
    assert receipt == restored
    assert not any(restored[k] for k in ('service_config_changed', 'current_records_merged',
        'access_database_restored', 'model_inference_tested', 'live_workflow_tested'))
    assert not list(Path(restored['staging_folder']).glob('*failure*'))


def test_mismatched_expected_digest_rejected_before_accessing_target(source):
    result, options = exported(source)
    options['expected_sha'] = 'a' * 64
    with pytest.raises(ValueError, match='expected fingerprint'):
        transfer.restore_staging(result['bundle_file'], None, **options)
    assert not options['output_dir'].exists()


@pytest.mark.parametrize('change', ['bytes', 'extra', 'wrong_text', 'missing'])
def test_tampered_bundle_never_reaches_target_even_with_matching_file_digest(source, change):
    result, options = exported(source)
    path = Path(result['bundle_file'])
    rewrite_archive(path, change)
    options['expected_sha'] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError): transfer.restore_staging(path, None, **options)
    assert not options['output_dir'].exists()


def test_populated_or_initialized_target_never_overwritten(source, empty_target):
    result, options = exported(source)
    empty_target.initialize()
    before = backup_snapshot(empty_target)
    with pytest.raises(ValueError, match='no tables or views'):
        transfer.restore_staging(result['bundle_file'], empty_target, **options)
    assert backup_snapshot(empty_target) == before
    with pytest.raises(ValueError, match='no tables or views'):
        transfer.restore_staging(result['bundle_file'], source[0], **options)
    assert not options['output_dir'].exists()


def test_production_database_name_refused_without_connection(source):
    result, options = exported(source)
    db = Database('mysql+pymysql://synthetic:unused@127.0.0.1:1/risk_app')
    try:
        with pytest.raises(ValueError, match='risk_stage_'):
            transfer.restore_staging(result['bundle_file'], db, **options)
    finally: db.close()


def test_git_output_refused_before_schema_initialization(source, empty_target, tmp_path):
    result, options = exported(source)
    checkout = tmp_path / 'checkout'
    checkout.mkdir()
    (checkout / '.git').write_text('gitdir: synthetic', encoding='utf-8')
    options['output_dir'] = checkout / 'private'
    with pytest.raises(ValueError, match='outside Git'):
        transfer.restore_staging(result['bundle_file'], empty_target, **options)
    from sqlalchemy import inspect
    assert inspect(empty_target.engine).get_table_names() == []


def test_changed_archive_path_does_not_change_already_verified_restore(source, empty_target, monkeypatch):
    result, options = exported(source)
    original = transfer.private_folder
    def change_path(folder):
        Path(result['bundle_file']).write_bytes(b'changed-after-verification')
        return original(folder)
    monkeypatch.setattr(transfer, 'private_folder', change_path)
    restored = transfer.restore_staging(result['bundle_file'], empty_target, **options)
    assert restored['bundle_sha256'] == result['bundle_sha256']
    assert backup_snapshot(empty_target) == backup_snapshot(source[0])


def test_restore_failure_is_recorded_without_claiming_success(source, empty_target, monkeypatch):
    result, options = exported(source)
    import app.migration
    def fail(*args): raise ValueError('private-source-error-must-not-leak')
    monkeypatch.setattr(app.migration, 'restore_snapshot', fail)
    with pytest.raises(ValueError): transfer.restore_staging(result['bundle_file'], empty_target, **options)
    failure = next(options['output_dir'].glob('*/restore-failure.json')).read_text(encoding='utf-8')
    assert 'private-source-error' not in failure
    assert json.loads(failure)['business_restore_committed'] is False
    assert not list(options['output_dir'].glob('*/restore-result.json'))
    assert not any(backup_snapshot(empty_target)['tables'].values())


def test_access_backup_is_preserved_but_not_activated(source, empty_target, tmp_path):
    store = AccessStore('sqlite:///' + str(tmp_path / 'access.sqlite'), test=True)
    try:
        store.initialize()
        store.create_user('synthetic-member', 'synthetic-password-only', '합성 구성원', 'worker')
        before = access_snapshot(store)
        result = transfer.export_bundle(source[0], **source[1], access_store=store)
        restored = transfer.restore_staging(result['bundle_file'], empty_target,
            expected_sha=result['bundle_sha256'], output_dir=tmp_path / 'private-restore')
        assert restored['access_backup_staged'] and not restored['access_database_restored']
        actual = json.loads((Path(restored['staging_folder']) / 'access-database.json').read_text(encoding='utf-8'))
        assert actual == before == access_snapshot(store)
    finally: store.engine.dispose()
