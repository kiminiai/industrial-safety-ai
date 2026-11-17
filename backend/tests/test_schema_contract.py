import json
import re

import pytest
from sqlalchemy import event, inspect, insert

from app import tables, tbm_schema, field_observations
from app.access_store import AccessStore, metadata as access_metadata
from app.access_backup import snapshot
from app.db import Database
from app.migration import backup_snapshot
from app.schema_contract import audit, render_markdown
from scripts import check_schema_contract as cli


@pytest.fixture
def stores(tmp_path):
    db = Database.for_test(tmp_path/'business.sqlite3'); db.initialize()
    access = AccessStore('sqlite:///'+str(tmp_path/'access.sqlite3'), test=True); access.initialize()
    try:
        yield db, access
    finally:
        access.engine.dispose(); db.close()


def test_structure_only_no_writes_or_business_reads_and_fingerprint_is_stable(stores):
    db, access = stores
    tbm_schema.initialize(db); field_observations.initialize(db)
    user = access.create_user('synthetic-secret-name', 'synthetic-secret-password', 'private-person', 'worker')
    before = backup_snapshot(db), snapshot(access)
    statements = []
    def capture(conn, cursor, statement, *args): statements.append(statement)
    for engine in (db.engine, access.engine): event.listen(engine, 'before_cursor_execute', capture)
    try:
        report = audit(db, access)
        assert audit(db, access) == report
    finally:
        for engine in (db.engine, access.engine): event.remove(engine, 'before_cursor_execute', capture)
    assert (backup_snapshot(db), snapshot(access)) == before
    assert report['verified'] and report['extensions'] == {'tbm': True, 'field_observations': True}
    assert report['databases']['access']['table_count'] == 13
    assert not report['database_writes_requested'] and not report['business_rows_read']
    raw = json.dumps(report)+render_markdown(report)
    assert all(s not in raw for s in ['synthetic-secret-name','synthetic-secret-password','private-person',user['user_id']])
    assert not any(re.match(r'\s*(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|REPLACE)\b', s, re.I) for s in statements)
    business_tables = (set(tables.metadata.tables) | set(tbm_schema.metadata.tables)
                       | set(field_observations.metadata.tables)) - {'schema_versions','tbm_extension_versions'}
    for table in business_tables | set(access_metadata.tables):
        assert not any(re.search(r'\bFROM\s+["`]?'+table+r'\b', s, re.I) for s in statements)
    assert not any('FROM service_users' in s for s in statements)
    document = render_markdown(report)
    assert '```mermaid' in document and 'tbm_preparation_requests -->|tbm_id, version| tbm_preparation_revisions' in document
    assert 'NULL' in document and 'application_revision_lookup' in raw


def test_absent_optional_schema_is_explicit_and_not_created(stores):
    db, access = stores; before = inspect(db.engine).get_table_names()
    report = audit(db, access)
    assert report['extensions'] == {'tbm': False, 'field_observations': False}
    assert report['versions']['tbm'] is None and report['versions']['account'] is None
    assert inspect(db.engine).get_table_names() == before


@pytest.mark.parametrize('drift', ['column', 'version', 'partial_tbm', 'account_table'])
def test_drift_rejected_without_automatic_repair(stores, drift):
    db, access = stores
    engine = access.engine if drift == 'account_table' else db.engine
    with engine.begin() as c:
        if drift == 'column': c.exec_driver_sql('ALTER TABLE sites ADD COLUMN unexpected TEXT')
        elif drift == 'version': c.execute(insert(tables.schema_versions).values(version=1, applied_at='synthetic'))
        elif drift == 'partial_tbm': tbm_schema.versions.create(c)
        else: c.exec_driver_sql('CREATE TABLE unexpected(secret TEXT)')
    before = inspect(engine).get_table_names()
    with pytest.raises(RuntimeError): audit(db, access)
    assert inspect(engine).get_table_names() == before


def test_observed_fingerprint_records_extra_index_without_claiming_exact_match(stores):
    db, access = stores; original = audit(db, access)
    with db.engine.begin() as c: c.exec_driver_sql('CREATE INDEX synthetic_extra ON sites(name)')
    changed = audit(db, access)
    assert original['shape_sha256'] != changed['shape_sha256']
    assert original['databases']['business']['declared_shape_sha256'] == changed['databases']['business']['declared_shape_sha256']
    assert 'extra indexes/unique constraints' in changed['not_validated']


def test_exports_do_not_overwrite_and_failures_do_not_print_secrets(stores, tmp_path, monkeypatch, capsys):
    report = audit(*stores); folder = tmp_path/'output'
    cli.write_report(folder, report)
    assert json.loads((folder/'schema-contract.json').read_text(encoding='utf-8')) == report
    before = (folder/'schema-contract.md').read_bytes()
    with pytest.raises(FileExistsError): cli.write_report(folder, report)
    assert (folder/'schema-contract.md').read_bytes() == before
    def failure(*args): raise RuntimeError('synthetic-password-and-private-host')
    monkeypatch.setattr(cli, 'Settings', failure)
    assert cli.main(['--runtime-dir', str(tmp_path), '--output-dir', str(tmp_path/'failed')]) == 2
    assert 'synthetic-password-and-private-host' not in capsys.readouterr().out
    assert not (tmp_path/'failed').exists()
