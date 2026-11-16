"""REAL MySQL tests; missing TEST_MYSQL_URL is SKIP, never counted as passing.

Use only an explicitly disposable database whose name starts with risk_test_.
No cloud deployment, source data or production database is used by these tests.
"""
import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import delete, select, insert
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from app.db import Database, WRITE_GATE
from app.ingest import ingest
from app.repository import Repository
from app.models import AssessmentInput, AssessmentUpdate, SiteInput
from app.errors import DomainError
from app.main import create_app
from app import tables as t
from app.migration import backup_snapshot,restore_snapshot,digest
from conftest import KEY
from test_storage_api import for_update

pytestmark=pytest.mark.mysql

@pytest.fixture
def mysql_db(source_bundle):
    url=os.environ.get('TEST_MYSQL_URL')
    if not url:pytest.skip('Live MySQL unavailable: TEST_MYSQL_URL is not configured.')
    if os.environ.get('MYSQL_TEST_ALLOW_RESET') != 'disposable_test_only':
        pytest.fail('Refusing database reset without MYSQL_TEST_ALLOW_RESET=disposable_test_only.')
    parsed=make_url(url)
    if parsed.drivername!='mysql+pymysql' or not (parsed.database or '').startswith('risk_test_'):
        pytest.fail('Refusing to clear a non-disposable database. TEST_MYSQL_URL must name risk_test_* with mysql+pymysql.')
    db=Database(url);db.initialize()
    def clear():
        with db.session(write=True) as c:
            for table in reversed(t.metadata.sorted_tables):
                if table.name=='operation_locks': c.execute(delete(table).where(table.c.lock_key != WRITE_GATE))
                elif table.name!='schema_versions':c.execute(delete(table))
    clear();ingest(db,source_bundle)
    try:yield db
    finally:clear();db.close()

@pytest.fixture
def mysql_client(mysql_db):
    app=create_app(database=mysql_db,api_key=KEY)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:yield c

@pytest.fixture
def payload(mysql_client):
    site=mysql_client.post('/api/v1/sites',json={'name':'합성 시험현장 🧪'}).json()
    return {'site_id':site['site_id'],'title':'합성 평가','document_state':'saved',
            'tasks':[{'name':'가상작업','risk_items':[{'hazard':'가상위험','measures':[{'text':'시험용'}]}]}]}

def test_real_mysql_and_utf8mb4(mysql_client,payload):
    assert mysql_client.get('/api/v1/capabilities').json()['storage']=='mysql'
    with mysql_client.app.state.repository.db.session() as c:
        version=c.execute('SELECT VERSION()').fetchone()[0]
        assert version.startswith(('8.4.','9.')) and 'mariadb' not in version.lower()
        assert c.execute('SELECT @@character_set_connection').fetchone()[0]=='utf8mb4'
    r=mysql_client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'mysql-save-001'})
    assert r.status_code==201 and r.json()['site_name']=='합성 시험현장 🧪'
    assert mysql_client.get('/api/v1/assessments/'+r.json()['assessment_id']).json()==r.json()

def test_real_mysql_parallel_idempotency(mysql_db,mysql_client,payload):
    repo=Repository(mysql_db);body=AssessmentInput.model_validate(payload)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(lambda _:repo.save(body,'mysql-parallel-key'),range(4)))
    assert len({r['assessment_id'] for r in rows})==1 and repo.summary()['assessments']==1


def test_real_mysql_parallel_site_retry_survives_restore(mysql_db):
    repo=Repository(mysql_db);body=SiteInput(name='합성 현장 재전송 🧪')
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(lambda _:Repository(mysql_db).create_site(body,'mysql-site-parallel'),range(4)))
    assert all(row==rows[0] for row in rows) and repo.sites()['total']==1
    snapshot=backup_snapshot(mysql_db)
    with mysql_db.session(write=True) as c:
        for table in reversed(t.metadata.sorted_tables):
            if table.name=='operation_locks':c.execute(delete(table).where(table.c.lock_key != WRITE_GATE))
            elif table.name!='schema_versions':c.execute(delete(table))
    assert restore_snapshot(mysql_db,snapshot)['mode']=='copied_and_verified'
    assert repo.create_site(body,'mysql-site-parallel')==rows[0]
    assert repo.sites()['total']==1


def test_real_mysql_same_site_key_concurrent_different_inputs(mysql_db):
    def create(index):
        try:return Repository(mysql_db).create_site(SiteInput(name=f'합성 현장 {index}'),'mysql-site-conflict')['site_id']
        except DomainError as exc:return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(create,range(2)))
    assert results.count('IDEMPOTENCY_CONFLICT')==1
    assert Repository(mysql_db).sites()['total']==1

def test_real_mysql_parallel_version_conflict(mysql_db,mysql_client,payload):
    repo=Repository(mysql_db);first=repo.save(AssessmentInput(**payload),'mysql-first-key')
    body=for_update(first)
    def run(i):
        try:return repo.save(AssessmentUpdate(**(body|{'title':f'수정{i}'})),f'mysql-update-{i}',first['assessment_id'])['version']
        except DomainError as exc:return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
    assert sorted(map(str,results))==['2','VERSION_CONFLICT']

def test_real_mysql_reimport_nulls(mysql_db,source_bundle):
    assert ingest(mysql_db,source_bundle)['inserted']==0
    with mysql_db.session() as c:
        rows=c.execute(select(t.source_records).order_by(t.source_records.c.source_row)).fetchall()
    assert [json.loads(r['raw_json']) for r in rows]==source_bundle['records']

def test_real_mysql_failure_rolls_back(mysql_client,payload):
    payload['tasks'][0]['risk_items'][0]['catalog_id']='missing'
    r=mysql_client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'mysql-rollback'})
    assert r.status_code==422
    with mysql_client.app.state.repository.db.session() as c:
        assert c.execute('SELECT count(*) FROM idempotency_keys').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM assessments').fetchone()[0]==0

def test_real_mysql_longtext_snapshot(mysql_client,payload):
    payload['tasks'][0]['risk_items'][0]['measures']=[{'text':'가'*9000} for _ in range(4)]
    r=mysql_client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'mysql-large-json'})
    assert r.status_code==201
    aid=r.json()['assessment_id']
    assert mysql_client.get('/api/v1/assessments/'+aid+'/revisions/1').json()==r.json()

def test_real_mysql_case_sensitive_idempotency(mysql_client,payload):
    for key in ('CaseKey-123','casekey-123'):
        assert mysql_client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':key}).status_code==201
    assert mysql_client.get('/api/v1/assessments').json()['total']==2

def test_real_mysql_backup_restore(mysql_db,mysql_client,payload):
    r=mysql_client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'mysql-backup-key'})
    assert r.status_code==201
    original=backup_snapshot(mysql_db)
    with mysql_db.session(write=True) as c:
        for table in reversed(t.metadata.sorted_tables):
            if table.name=='operation_locks': c.execute(delete(table).where(table.c.lock_key != WRITE_GATE))
            elif table.name!='schema_versions':c.execute(delete(table))
    restored=restore_snapshot(mysql_db,original)
    assert restored['mode']=='copied_and_verified'
    assert backup_snapshot(mysql_db)['hashes']==original['hashes']
