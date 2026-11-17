import copy
import csv
import io
import json
import pytest
from pydantic import ValidationError
from sqlalchemy import update
from app.assessment_checks import check_assessment
from app.assessment_input_review import ReviewRequest
from app.migration import backup_snapshot
from app import tables
from test_access_api import access,auth,draft
from test_storage_api import for_update


def payload(current='미기재',level='미평가',measures=None):
    return {'document_state':'saved','tasks':[{'risk_items':[{'current_measures':current,
        'current_risk_level':level,'expected_risk_level':None,'measures':measures or []}]}]}


@pytest.mark.parametrize('value',['미기재',' 미입력 ','미작성','작성중'])
def test_placeholders_are_not_silently_accepted_or_replaced(value):
    p=payload(current=value);before=copy.deepcopy(p);r=check_assessment(p)
    assert {w['code'] for w in r['warnings']}=={'CURRENT_MEASURES_NOT_RECORDED','CURRENT_RISK_LEVEL_UNASSESSED'}
    assert p==before and r['source_modified'] is False and r['actual_measures_verified'] is False
    assert r['policy_version']=='assessment-input-checks-v2'


@pytest.mark.parametrize('value',['없음','현재 안전조치 없음','미기재 여부를 확인한 후 점검 실시','장비 점검'])
def test_explicit_none_or_substrings_are_not_placeholder_missing(value):
    r=check_assessment(payload(current=value,level='하'))
    assert r['warning_count']==0
    # Low risk with no additional measure is not automatically a missing mitigation.
    assert r['safety_assessed'] is False


def test_current_control_list_and_unassessed_expected_level_are_precise():
    p=payload(current=None,level='중',measures=[{'text':'대책'}]);risk=p['tasks'][0]['risk_items'][0]
    risk.update(current_measure_items=['확인한 조치','미기재','미작성'],expected_risk_level='미평가')
    r=check_assessment(p)
    assert r['warning_count']==2
    assert r['warnings'][0]['field'].endswith('current_measure_items.1')
    assert r['warnings'][1]['code']=='EXPECTED_RISK_LEVEL_NOT_ASSESSED'


@pytest.mark.parametrize('bad',[[],[{'assessment_id':'a','version':True}],
    [{'assessment_id':'a','version':0}],[{'assessment_id':'=formula','version':1}],
    [{'assessment_id':'a','version':1}]*2,[{'assessment_id':str(i),'version':1} for i in range(51)]])
def test_invalid_or_duplicate_selection_rejected(bad):
    with pytest.raises(ValidationError):ReviewRequest.model_validate({'revisions':bad})


def test_read_only_bulk_exact_revisions_csv_and_permissions(access):
    c,store,*_,tokens=access;doc=draft(c,tokens,'saved');aid=doc['assessment_id']
    change=for_update(doc);change['tasks'][0]['risk_items'][0].update(current_measures='미기재',current_risk_level='미평가')
    r=c.put('/api/v1/assessments/'+aid,json=change,headers={**auth(tokens),'Idempotency-Key':'input-review-update-1'})
    assert r.status_code==200,r.text
    body={'revisions':[{'assessment_id':aid,'version':2},{'assessment_id':aid,'version':1}]}
    path='/api/v1/admin/assessments/input-review'
    before=backup_snapshot(c.app.state.repository.db)['hashes']
    assert c.post(path,json=body).status_code==401
    assert c.post(path,json=body,headers=auth(tokens,'worker')).status_code==403
    r=c.post(path,json=body,headers=auth(tokens));assert r.status_code==200,r.text
    result=r.json();assert [v['version'] for v in result['items']]==[2,1]
    assert 'CURRENT_MEASURES_NOT_RECORDED' in [v['code'] for v in result['items'][0]['warnings']]
    assert 'CURRENT_MEASURES_MISSING' in [v['code'] for v in result['items'][1]['warnings']]
    assert not result['approval_assessed'] and not result['safety_assessed'] and not result['source_modified']
    assert r.headers['Cache-Control']=='no-store'
    r=c.post(path+'.csv',json=body,headers=auth(tokens));assert r.status_code==200,r.text
    rows=list(csv.DictReader(io.StringIO(r.text.lstrip('\ufeff'))))
    assert rows and rows[0]['version']=='2' and 'hazard' not in rows[0]
    assert doc['title'] not in r.text
    assert doc['tasks'][0]['risk_items'][0]['hazard'] not in r.text
    assert backup_snapshot(c.app.state.repository.db)['hashes']==before


def test_missing_revision_fails_whole_selection_and_empty_warning_row_is_kept(access):
    c,_,*_,tokens=access;doc=draft(c,tokens,'saved');aid=doc['assessment_id'];path='/api/v1/admin/assessments/input-review'
    body={'revisions':[{'assessment_id':aid,'version':1},{'assessment_id':'missing','version':1}]}
    r=c.post(path,json=body,headers=auth(tokens));assert r.status_code==404
    assert r.json()['error']['code']=='ASSESSMENT_REVISION_NOT_FOUND'
    change=for_update(doc);change['tasks'][0]['risk_items'][0].update(current_measures='없음',current_risk_level='하')
    r=c.put('/api/v1/assessments/'+aid,json=change,headers={**auth(tokens),'Idempotency-Key':'input-review-valid-1'})
    assert r.status_code==200
    r=c.post(path+'.csv',json={'revisions':[{'assessment_id':aid,'version':2}]},headers=auth(tokens))
    rows=list(csv.DictReader(io.StringIO(r.text.lstrip('\ufeff'))))
    assert len(rows)==1 and rows[0]['warning_code']=='' and rows[0]['input_review_status']=='no_missing_inputs_detected'


def test_corrupt_snapshot_identity_is_rejected(access):
    c,_,*_,tokens=access;doc=draft(c,tokens,'saved');aid=doc['assessment_id'];db=c.app.state.repository.db
    with db.session(write=True) as connection:
        connection.execute(update(tables.assessment_revisions).where(tables.assessment_revisions.c.assessment_id==aid)
            .values(snapshot_json=json.dumps({**doc,'assessment_id':'wrong'})))
    r=c.post('/api/v1/admin/assessments/input-review',json={'revisions':[{'assessment_id':aid,'version':1}]},headers=auth(tokens))
    assert r.status_code==503 and r.json()['error']['code']=='ASSESSMENT_REVISION_INVALID'
