"""Offline tests are not a claim that a live MySQL server has been tested."""
import copy
import hashlib
import json
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select, create_mock_engine, insert, text, inspect, func
from sqlalchemy.dialects.mysql import dialect
from sqlalchemy.exc import IntegrityError
from app.db import Database, Session, insert_if_absent, _legacy_sql
from app import tables as t
from app.manage import mysql_schema_sql
from app.migration import (read_legacy_sqlite, migrate_sqlite, apply_snapshot,
                           backup_snapshot, restore_snapshot, digest)
from app.models import AssessmentInput
from app.repository import Repository
from test_storage_api import save, for_update

@pytest.fixture
def legacy(tmp_path):
    path=tmp_path/'legacy.sqlite3'
    c=sqlite3.connect(path)
    c.executescript(Path(__file__).with_name('fixtures').joinpath('legacy_schema.sql').read_text())
    source={'document_id':'doc_test','source_name':'가상.xlsx','sheet_name':'가상','sha256':'a'*64,
            'imported_at':'2026-11-03T00:00:00+00:00','record_count':1,'usage_scope':'local_only_pending_enterprise_approval'}
    c.execute('INSERT INTO source_documents VALUES(?,?,?,?,?,?,?)',tuple(source.values()))
    raw=json.dumps({'원문':'가상 원문\nemoji 🧪','공란':None},ensure_ascii=False)
    c.execute('INSERT INTO source_records VALUES(?,?,?,?,?,?)',('rec_test','doc_test',2,'가상-1',raw,hashlib.sha256(raw.encode()).hexdigest()))
    c.execute('INSERT INTO document_chunks VALUES(?,?,?,?,?)',('chk_test','rec_test','doc_test','가상 근거',2))
    c.execute('INSERT INTO hazard_catalog VALUES(?,?,?,?,?,?,?,?,?,?)',('cat_test','rec_test','chk_test','가상작업','가상위험','가상유형',None,'','미평가',None))
    c.commit(); c.close(); return path

@pytest.fixture
def emptydb(tmp_path):
    db=Database.for_test(tmp_path/'destination.db'); db.initialize(); yield db; db.close()

@pytest.mark.parametrize('url',['x.db','sqlite:///file.db','sqlite:///:memory:','postgresql://user:pass@host/db','mysql://user:pass@host/db'])
def test_runtime_rejects_non_mysql(url):
    with pytest.raises(ValueError): Database(url)

@pytest.mark.parametrize('url',[
    'mysql+pymysql://user@127.0.0.1/db','mysql+pymysql://user:pw@127.0.0.1/',
    'mysql+pymysql://user:pw@127.0.0.1/invalid-db',
    'mysql+pymysql://user:pw@127.0.0.1/db?charset=latin1'])
def test_mysql_config_failures_before_connect(url):
    with pytest.raises(ValueError): Database(url)

def test_mysql_schema_compiles_without_sqlite_statements():
    sql=mysql_schema_sql()
    assert 'ENGINE=InnoDB' in sql and 'utf8mb4_0900_bin' in sql
    assert sql.count('CREATE TABLE')==len(t.metadata.tables)
    for forbidden in ('PRAGMA','ON CONFLICT','INSERT OR IGNORE','AUTOINCREMENT','WITHOUT ROWID'):
        assert forbidden not in sql
    assert 'raw_json LONGTEXT' in sql and 'snapshot_json LONGTEXT' in sql
    assert 'response_json LONGTEXT' in sql and 'output_json LONGTEXT' in sql
    assert '`rank`' in sql and '`key`' in sql
    assert 'elapsed_ms DOUBLE' in sql

def test_mysql_insert_if_absent_compiles_with_immutable_hash():
    class Capture:
        dialect='mysql'
        def execute(self,statement): self.statement=statement
    c=Capture()
    insert_if_absent(c,t.idempotency_keys,{'scope':'create','key':'key-0001','request_hash':'a'*64,'response_json':None,'created_at':'now'},['scope','key'])
    sql=str(c.statement.compile(dialect=dialect()))
    assert 'ON DUPLICATE KEY UPDATE scope = idempotency_keys.scope' in sql
    assert 'INSERT IGNORE' not in sql
    assert 'request_hash =' not in sql

def test_mysql_for_update_not_ignored():
    sql=str(select(t.assessments.c.version).with_for_update().compile(dialect=dialect()))
    assert sql.endswith('FOR UPDATE')

@pytest.mark.parametrize('sql,values',[("SELECT '?' AS x, ? AS y",['actual']),('SELECT "?", ?', [None]),("SELECT 'it''s ?' AS x, ? AS y",[2])])
def test_legacy_parameters_are_bound_not_interpolated(sql,values):
    stmt,params=_legacy_sql(sql,values)
    assert params=={'p0':values[0]}
    assert ':p0' in str(stmt)

def test_legacy_parameter_count_mismatch():
    with pytest.raises(ValueError): _legacy_sql('SELECT ?,?', [1])

def test_migration_preserves_null_empty_unicode_and_ids(legacy,emptydb):
    before=hashlib.sha256(legacy.read_bytes()).hexdigest()
    source=read_legacy_sqlite(legacy)
    report=migrate_sqlite(legacy,emptydb)
    assert report['mode']=='copied_and_verified' and report['tables']['source_records']['rows']==1
    with emptydb.session() as c:
        assert c.execute('SELECT raw_json FROM source_records').fetchone()[0]==source['source_records'][0]['raw_json']
        row=c.execute('SELECT current_measures,additional_measures,original_risk_grade FROM hazard_catalog').fetchone()
        assert row['current_measures'] is None and row['additional_measures']=='' and row['original_risk_grade']=='미평가'
    assert before==hashlib.sha256(legacy.read_bytes()).hexdigest()

def test_migration_repeat_is_noop(legacy,emptydb):
    migrate_sqlite(legacy,emptydb)
    assert migrate_sqlite(legacy,emptydb)['written']==0
    assert Repository(emptydb).summary()['source_records']==1

def test_migration_dry_run_is_read_only(legacy,emptydb):
    r=migrate_sqlite(legacy,emptydb,dry_run=True)
    assert r['mode']=='dry_run' and r['written']==0
    assert Repository(emptydb).summary()['source_records']==0

def test_migration_conflicting_target_is_not_overwritten(legacy,emptydb):
    migrate_sqlite(legacy,emptydb)
    with emptydb.session(write=True) as c: c.execute(t.hazard_catalog.update().values(hazard='원본과 다른 가상값'))
    with pytest.raises(ValueError,match='not empty'): migrate_sqlite(legacy,emptydb)
    assert Repository(emptydb).catalog()['items'][0]['hazard']=='원본과 다른 가상값'

def test_migration_bad_fk_rolls_back_all_tables(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy)
    snapshot['source_records'][0]['document_id']='missing'
    snapshot['document_chunks'][0]['document_id']='missing'
    with pytest.raises(IntegrityError): apply_snapshot(emptydb,snapshot)
    assert all(x==0 for x in Repository(emptydb).summary().values())

def test_migration_new_table_no_silent_loss(legacy):
    c=sqlite3.connect(legacy);c.execute('CREATE TABLE unforeseen(x TEXT)');c.close()
    with pytest.raises(ValueError,match='Unexpected'): read_legacy_sqlite(legacy)

def test_migration_oversize_field_never_truncated(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy);snapshot['source_documents'][0]['source_name']='x'*501
    with pytest.raises(ValueError,match='exceeds'): apply_snapshot(emptydb,snapshot)
    assert Repository(emptydb).summary()['source_documents']==0

def test_backup_hash_tamper_rejected(client,emptydb):
    backup=backup_snapshot(client.app.state.repository.db)
    backup['tables']['source_records'][0]['raw_json']='tampered'
    with pytest.raises(ValueError,match='hash'): restore_snapshot(emptydb,backup)
    assert Repository(emptydb).summary()['source_records']==0

def test_large_snapshot_roundtrip_exceeds_mysql_text_limit(client,assessment_payload):
    assessment_payload['tasks'][0]['risk_items'][0]['measures']=[{'text':'가'*5000} for _ in range(8)]
    r=save(client,assessment_payload,'big-json-key-001')
    assert r.status_code==201
    aid=r.json()['assessment_id']
    with client.app.state.repository.db.session() as c:
        value=c.execute(select(t.assessment_revisions.c.snapshot_json).where(t.assessment_revisions.c.assessment_id==aid)).scalar()
    assert len(value.encode())>65535
    assert client.get('/api/v1/assessments/'+aid+'/revisions/1').json()==r.json()

def test_many_parallel_creates_same_key_one_record(client,assessment_payload):
    repo=client.app.state.repository; payload=AssessmentInput.model_validate(assessment_payload)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda _:repo.save(payload,'eight-workers-key'),range(8)))
    assert len({r['assessment_id'] for r in results})==1
    assert repo.summary()['assessments']==1

def test_detail_read_count_is_bounded(client,assessment_payload):
    from sqlalchemy import event
    assessment_payload['tasks']=[{'name':f'가상{i}','risk_items':[{'hazard':f'가상{j}','measures':[{'text':'가상'}]} for j in range(10)]} for i in range(10)]
    data=save(client,assessment_payload,'bounded-queries').json(); engine=client.app.state.repository.db.engine; calls=[]
    def capture(conn,cursor,statement,params,context,many):
        if statement.lstrip().upper().startswith('SELECT'): calls.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        result=client.get('/api/v1/assessments/'+data['assessment_id'])
        assert result.status_code==200 and len(calls)==4
    finally:event.remove(engine,'before_cursor_execute',capture)

@pytest.mark.parametrize('field,value', [('source_row','2'),('source_row',True),('source_row',2147483648)])
def test_bad_integer_snapshot_before_write(legacy,emptydb,field,value):
    snapshot=read_legacy_sqlite(legacy);snapshot['source_records'][0][field]=value
    with pytest.raises(ValueError,match='integer'):apply_snapshot(emptydb,snapshot)
    assert Repository(emptydb).summary()['source_records']==0


def test_changed_raw_hash_is_not_blessed(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy);snapshot['source_records'][0]['raw_json']='{"modified":true}'
    with pytest.raises(ValueError,match='hash'):apply_snapshot(emptydb,snapshot)
    assert Repository(emptydb).summary()['source_documents']==0


def test_source_count_mismatch_is_rejected(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy);snapshot['source_documents'][0]['record_count']=999
    with pytest.raises(ValueError,match='record_count'):apply_snapshot(emptydb,snapshot)


def test_conflicting_provenance_is_rejected(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy);snapshot['document_chunks'][0]['source_row']=99
    with pytest.raises(ValueError,match='provenance'):apply_snapshot(emptydb,snapshot)


def test_bad_unicode_not_silently_replaced(legacy,emptydb):
    snapshot=read_legacy_sqlite(legacy);snapshot['source_documents'][0]['source_name']='bad\ud800text'
    with pytest.raises(ValueError,match='Unicode'):apply_snapshot(emptydb,snapshot)


def test_mysql_constraint_names_are_not_duplicated():
    import re
    for table in t.metadata.sorted_tables:
        names=[constraint.name for constraint in table.constraints if constraint.name]
        assert len(names)==len(set(names)), table.name
    sql=mysql_schema_sql()
    assert 'uq_source_records_document_id_source_row' in sql
    assert 'uq_source_records_document_id_management_id' in sql
    assert 'AUTO_INCREMENT' not in sql
    assert all(line==line.rstrip() for line in sql.splitlines())
