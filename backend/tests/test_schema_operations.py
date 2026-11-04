import os
import pytest
from sqlalchemy import insert, select, text, update, delete
from app.db import Database, database_url_from_env, WRITE_GATE
from app import tables as t
from app.schema_validation import verify_schema
from app.operations import recover_stale_drafts
from app.migration import backup_snapshot


def test_individual_env_credentials_are_not_interpolated(monkeypatch):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    for k,v in {'MYSQL_HOST':'127.0.0.1','MYSQL_PORT':'3306','MYSQL_DATABASE':'risk_dev',
                'MYSQL_USER':'local_user','MYSQL_PASSWORD':'not-real:@/%#password'}.items():
        monkeypatch.setenv(k,v)
    url=database_url_from_env()
    assert url.password=='not-real:@/%#password' and url.query['charset']=='utf8mb4'
    assert 'not-real' not in str(url)

@pytest.mark.parametrize('port',['0','65536','abc','1.5'])
def test_bad_env_port_rejected(monkeypatch,port):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    for k,v in {'MYSQL_HOST':'127.0.0.1','MYSQL_PORT':port,'MYSQL_DATABASE':'risk_dev','MYSQL_USER':'test','MYSQL_PASSWORD':'not-real'}.items():
        monkeypatch.setenv(k,v)
    with pytest.raises(ValueError,match='MYSQL_PORT'): database_url_from_env()


def test_missing_env_fails_without_credentials_in_error(monkeypatch):
    for k in ('DATABASE_URL','MYSQL_HOST','MYSQL_DATABASE','MYSQL_USER','MYSQL_PASSWORD'):
        monkeypatch.delenv(k,raising=False)
    with pytest.raises(ValueError,match='Set DATABASE_URL'): database_url_from_env()


def test_deep_check_and_idempotent_initialize(client):
    db=client.app.state.repository.db
    before=backup_snapshot(db)['hashes']
    db.initialize();db.check_ready(deep=True)
    assert backup_snapshot(db)['hashes']==before
    with db.session() as c:
        assert c.execute(select(t.operation_locks).where(t.operation_locks.c.lock_key==WRITE_GATE)).fetchone()


def test_existing_unexpected_table_not_blessed(tmp_path):
    db=Database.for_test(tmp_path/'bad.db')
    with db.engine.begin() as c:c.exec_driver_sql('CREATE TABLE random_business(secret TEXT)')
    with pytest.raises(RuntimeError,match='Unexpected'):db.initialize()
    from sqlalchemy import inspect
    assert inspect(db.engine).get_table_names()==['random_business']
    db.close()


def test_altered_columns_rejected(client):
    db=client.app.state.repository.db
    with db.engine.begin() as c:c.exec_driver_sql('ALTER TABLE sites ADD COLUMN unexpected TEXT')
    with pytest.raises(RuntimeError,match='columns'):db.check_ready(deep=True)
    with pytest.raises(RuntimeError,match='columns'):db.initialize()


def test_other_version_never_auto_migrated(client):
    db=client.app.state.repository.db
    with db.session(write=True) as c:c.execute(update(t.schema_versions).values(version=999))
    with pytest.raises(RuntimeError,match='reviewed migration'):db.initialize()
    with db.session() as c:assert c.execute(select(t.schema_versions.c.version)).scalar()==999


def test_missing_gate_fails_readiness(client):
    db=client.app.state.repository.db
    with db.session(write=True) as c:c.execute(delete(t.operation_locks).where(t.operation_locks.c.lock_key==WRITE_GATE))
    with pytest.raises(RuntimeError,match='gate'):db.check_ready()


def test_exclusive_requires_write(client):
    with pytest.raises(ValueError):
        with client.app.state.repository.db.session(exclusive=True):pass


def test_stale_run_plan_apply_does_not_claim_success(client):
    db=client.app.state.repository.db
    with db.session(write=True) as c:
        c.execute(insert(t.ai_runs).values(run_id='run_stale',work_text='합성',model_name='test',
            prompt_version='test',status='running',created_at='2020-01-01T00:00:00+00:00'))
    plan=recover_stale_drafts(db)
    assert plan['matched']==1 and plan['changed']==0
    with pytest.raises(ValueError,match='Stop'):recover_stale_drafts(db,apply=True)
    result=recover_stale_drafts(db,apply=True,workers_stopped=True)
    assert result['changed']==1 and not result['automatically_retried']
    with db.session() as c:
        row=c.execute(select(t.ai_runs).where(t.ai_runs.c.run_id=='run_stale')).fetchone()
    assert row['status']=='failed' and row['error_code']=='WORKER_INTERRUPTED' and row['output_json'] is None
    assert recover_stale_drafts(db,apply=True,workers_stopped=True)['changed']==0
