import csv
from io import StringIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from app import field_observations as field
from app.db import Database
from app.main import create_app
from app.migration import backup_snapshot, restore_snapshot
from app.tbm_schema import initialize as initialize_tbm

KEY='synthetic-only-field-observation-key-123456789'


@pytest.fixture
def environment(tmp_path):
    db=Database.for_test(tmp_path/'review.db')
    db.initialize();field.initialize(db);initialize_tbm(db);db.check_ready(deep=True)
    with TestClient(create_app(database=db,api_key=KEY),headers={'X-Project-Key':KEY}) as client:
        site=client.post('/api/v1/sites',json={'name':'합성 시험장'}).json()
        body={'site_id':site['site_id'],'title':'합성 평가표','document_state':'saved',
              'tasks':[{'name':'시험 작업','risk_items':[{'hazard':'시험 항목'}]}]}
        doc=client.post('/api/v1/assessments',json=body,headers={'Idempotency-Key':'field-trial-save-001'}).json()
        yield client,db,f"/api/v1/assessments/{doc['assessment_id']}/revisions/1/observations"
    db.close()


def record():
    return {'protocol':'pilot-1','participant':'P01','scenario':'handcart','conditions':'같은 시험 조건',
            'baseline_reference':'기존 결과물 A','reviewer':'R01','notes':'=합성 수식 차단',
            'manual':{'outcome':'completed','seconds':120,'missed_risks':1},
            'assisted':{'outcome':'completed','seconds':100,'missed_risks':0}}


def test_paired_observation_retry_concurrent_edit_and_csv(environment):
    client,db,base=environment;url=base+'/'+str(uuid4())
    data={'expected_version':0,'observation':record()}
    first=client.put(url,json=data)
    assert first.status_code==200 and first.json()['difference']=={
        'seconds':-20,'missed_risks':-1,'rework_requests':None,'unsuitable_measures':None}
    assert client.put(url,json=data).json()==first.json()
    assert len(client.get(base).json()['items'])==1
    edited={**record(),'notes':'=다른 메모'}
    assert client.put(url,json={'expected_version':1,'observation':edited}).json()['version']==2
    assert client.put(url,json={'expected_version':1,'observation':record()}).status_code==409
    export=client.get('/api/v1/field-observations/export.csv',params={'protocol':'pilot-1','scenario':'handcart'})
    rows=list(csv.DictReader(StringIO(export.content.decode('utf-8-sig'))))
    assert len(rows)==1 and rows[0]['관찰 메모']=="'=다른 메모"
    assert rows[0]['중요 위험 누락(건) SafeMate']=='0' and rows[0]['부적절한 대책(건) SafeMate']==''
    assert float(rows[0]['작성 시간(초) 차이(SafeMate-기존)'])==-20


def test_incomplete_review_keeps_unknown_counts_and_requires_actual_reviewer(environment):
    client,_,base=environment;url=base+'/'+str(uuid4())
    draft=record();draft['assisted']['outcome']='stopped'
    assert all(v is None for v in client.put(url,json={'expected_version':0,'observation':draft}).json()['difference'].values())
    draft['reviewer']=''
    assert client.put(url,json={'expected_version':1,'observation':draft}).status_code==422
    assert client.get(base.replace('/1/observations','/999/observations')).status_code==404


def test_observations_backup_restore_with_tbm_and_older_backup(environment,tmp_path):
    client,source,base=environment
    client.put(base+'/'+str(uuid4()),json={'expected_version':0,'observation':record()}).raise_for_status()
    backup=backup_snapshot(source)
    assert backup['format'].endswith('tbm-v1-observations-v1')
    target=Database.for_test(tmp_path/'restored.db')
    try:
        target.initialize();initialize_tbm(target)
        with pytest.raises(ValueError,match='Initialize field observations'):restore_snapshot(target,backup)
        field.initialize(target)
        assert restore_snapshot(target,backup)['mode']=='copied_and_verified'
        assert backup_snapshot(target)['hashes']==backup['hashes']
        legacy={**backup,'format':'risk-backend-logical-v2-tbm-v1',
                'tables':{k:v for k,v in backup['tables'].items() if k!='field_observations'},
                'hashes':{k:v for k,v in backup['hashes'].items() if k!='field_observations'}}
        with pytest.raises(ValueError,match='cannot overwrite'):restore_snapshot(target,legacy)
    finally:target.close()
