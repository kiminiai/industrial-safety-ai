"""Synthetic measure lifecycle regressions; no field-completion claims."""
import copy
import hashlib
import io
import json
import pytest
from sqlalchemy import select, update
from app.db import Database
from app.models import AssessmentInput
from app.repository import Repository, dump
from app.migration import backup_snapshot, restore_snapshot
from app.assessment_csv import build_assessment_csv
from app.assessment_export import build_assessment_xlsx
from app import tables, tbm_schema
from app.tbm_education import build_content
from test_storage_api import for_update, save, CREATE
from test_tbm_preparations import env, post


def tracked(payload):
    payload = copy.deepcopy(payload)
    risk = payload['tasks'][0]['risk_items'][0]
    risk['current_measure_items'] = ['합성 통로 분리', '합성 장비 점검']
    risk['measures'] = [
        {'text':'합성 차단 장치 설치', 'implementation':{'status':'not_started'}},
        {'text':'합성 표지 부착', 'implementation':{'status':'implemented',
            'confirmed_by':'시험 확인자', 'confirmed_on':'2026-11-15', 'note':'합성 검증 기록'}},
        {'text':'합성 추가 검토'}]
    risk['completed_date'] = '2026-11-15'
    return payload


def first_risk(document):
    return document['tasks'][0]['risk_items'][0]


def test_roundtrip_review_history_no_automatic_completion(client, assessment_payload):
    payload = tracked(assessment_payload)
    response = save(client, payload)
    assert response.status_code == 201, response.text
    d = response.json(); url = CREATE+'/'+d['assessment_id']
    assert client.get(url).json() == d == client.get(url+'/revisions/1').json()
    assert save(client, payload).json() == d
    risk = first_risk(d)
    assert risk['current_measures'] == '합성 통로 분리\n합성 장비 점검'
    assert '합성 표지 부착' not in risk['current_measures']
    review = client.get(url+'/measure-review').json()
    assert not review['actual_measures_verified']
    assert [m['implementation']['status'] for m in review['items'][0]['adopted_measures']] == ['not_started','implemented','unconfirmed']
    body = for_update(d)  # Legacy editor omits new fields, but keeps unchanged text/IDs.
    body['title'] = '합성 제목 수정'
    d2 = client.put(url, json=body, headers={'Idempotency-Key':'tracking-update-1'}).json()
    assert first_risk(d2)['current_measure_items'] == risk['current_measure_items']
    assert first_risk(d2)['measures'][1]['implementation'] == risk['measures'][1]['implementation']
    assert client.get(url+'/measure-review?version=1').json() == review
    assert client.put(url, json=body, headers={'Idempotency-Key':'tracking-update-1'}).json() == d2
    assert client.put(url, json=body, headers={'Idempotency-Key':'tracking-stale-1'}).status_code == 409


@pytest.mark.parametrize('value', [
    {'status':'implemented'}, {'status':'implemented','confirmed_by':'  ','confirmed_on':'2026-11-15'},
    {'status':'implemented','confirmed_by':'시험'},
    {'status':'implemented','confirmed_by':'시험','confirmed_on':'2026-02-30'},
    {'status':'in_progress','confirmed_by':'시험'},
    {'status':'not_started','confirmed_on':'2026-11-15'},
    {'status':'safe'}, {'status':'implemented','confirmed_by':'시험','confirmed_on':'2026-11-15','verified':True},
])
def test_invalid_completion_is_rejected_without_write(client, assessment_payload, value):
    payload = tracked(assessment_payload)
    first_risk(payload)['measures'][0]['implementation'] = value
    assert save(client, payload).status_code == 422
    assert client.get('/api/v1/data/summary').json()['assessments'] == 0


@pytest.mark.parametrize('items, text', [([''],None), (['   '],None), (['x','x'],None),
    (['x'*1001],None), (['x']*31,None), (['x'],'different'), ([], 'old text'),
    (['x'*999+str(i) for i in range(11)],None)])
def test_invalid_current_list(client, assessment_payload, items, text):
    risk = first_risk(assessment_payload)
    risk.update(current_measure_items=items, current_measures=text)
    assert save(client, assessment_payload).status_code == 422


def test_current_list_edit_clear_and_legacy_conflict(client, assessment_payload):
    d = save(client, tracked(assessment_payload)).json(); url=CREATE+'/'+d['assessment_id']
    body=for_update(d); first_risk(body)['current_measures']='legacy replacement'
    assert client.put(url,json=body,headers={'Idempotency-Key':'list-conflict-1'}).status_code==409
    assert client.get(url).json()==d
    risk=first_risk(body); risk.update(current_measures=None,current_measure_items=['합성 새 조치'])
    new=client.put(url,json=body,headers={'Idempotency-Key':'list-edit-1'}).json()
    assert first_risk(new)['current_measures']=='합성 새 조치'
    body=for_update(new); first_risk(body).update(current_measures=None,current_measure_items=[])
    result=client.put(url,json=body,headers={'Idempotency-Key':'list-clear-1'})
    assert result.status_code==200
    codes=[w['code'] for w in client.get(url+'/checks').json()['warnings']]
    assert 'CURRENT_MEASURES_MISSING' in codes
    assert client.get(url+'/revisions/1').json()==d


def test_changed_measure_text_requires_new_confirmation(client, assessment_payload):
    d=save(client,tracked(assessment_payload)).json(); body=for_update(d)
    first_risk(body)['measures'][1]['text']='새로운 합성 표지 대책'
    url=CREATE+'/'+d['assessment_id']
    assert client.put(url,json=body,headers={'Idempotency-Key':'changed-measure-1'}).status_code==200
    review=client.get(url+'/measure-review').json()
    assert review['items'][0]['adopted_measures'][1]['implementation']['status']=='unconfirmed'
    assert first_risk(client.get(url+'/revisions/1').json())['measures'][1]['implementation']['status']=='implemented'


def test_explicit_status_reset_and_duplicate_disambiguation(client,assessment_payload):
    p=tracked(assessment_payload); risks=first_risk(p)
    risks['measures'][2]['text']=risks['measures'][1]['text']
    d=save(client,p).json(); url=CREATE+'/'+d['assessment_id']; body=for_update(d)
    assert client.put(url,json=body,headers={'Idempotency-Key':'duplicate-ambiguous'}).status_code==409
    for m in first_risk(body)['measures']: m['implementation']={'status':'unconfirmed'}
    r=client.put(url,json=body,headers={'Idempotency-Key':'explicit-reset-1'})
    assert r.status_code==200
    assert all(m['implementation']['status']=='unconfirmed' for m in first_risk(r.json())['measures'])


def test_legacy_idempotency_hash_and_response_stay_compatible(client,assessment_payload):
    d=save(client,assessment_payload).json()
    old_input=AssessmentInput.model_validate(assessment_payload).model_dump(mode='json')
    for task in old_input['tasks']:
        for r in task['risk_items']:
            r.pop('current_measure_items')
            for m in r['measures']:m.pop('implementation')
    old_digest=hashlib.sha256(dump(old_input).encode()).hexdigest()
    with client.app.state.repository.db.session() as c:
        assert c.execute(select(tables.idempotency_keys.c.request_hash)).scalar()==old_digest
    assert 'current_measure_items' not in first_risk(d)
    assert 'implementation' not in first_risk(d)['measures'][0]
    assert save(client,assessment_payload).json()==d


def test_exports_and_backup_restore_preserve_tracking(client,assessment_payload,tmp_path):
    d=save(client,tracked(assessment_payload)).json()
    csv=build_assessment_csv(d).decode('utf-8-sig')
    assert '미착수' in csv and '이행 완료(사용자 기록)' in csv and '시험 확인자' in csv
    from test_assessment_workflow import cells
    values=cells(build_assessment_xlsx(d))
    assert values['E7']=='합성 통로 분리\n합성 장비 점검'
    assert '이행 완료(사용자 기록)' in values['G7']
    db=Database.for_test(tmp_path/'restore.sqlite3'); db.initialize()
    try:
        restore_snapshot(db,backup_snapshot(client.app.state.repository.db))
        assert Repository(db).get(d['assessment_id'])==d
        assert build_assessment_xlsx(Repository(db).revision(d['assessment_id'],1))
    finally:db.close()


def test_tbm_reference_keeps_selected_revision_and_separates_measures(env):
    c,db,repo,p=env
    payload=tracked({'site_id':p['site_id'],'title':'합성 이행 검증','document_state':'saved',
                     'tasks':[{'name':'합성 작업','risk_items':[{'hazard':'합성 위험'}]}]})
    d=repo.save(AssessmentInput.model_validate(payload),'tracked-tbm-assessment')
    p['reference_chunk_ids']=[]
    p['assessment_reference']={'assessment_id':d['assessment_id'],'version':1}
    response=post(c,p)
    assert response.status_code==201,response.text
    tbm=response.json(); content=build_content(tbm)
    text='\n'.join(s.text for s in content.sections)
    assert '현재 조치(사용자 입력): 합성 통로 분리\n합성 장비 점검' in text
    assert '채택한 추가 대책: 합성 차단 장치 설치 [미착수]' in text
    assert '채택한 추가 대책: 합성 표지 부착 [이행 완료(사용자 기록)]' in text
    assert '채택한 추가 대책: 합성 추가 검토 [이행 미확인]' in text
    assert tbm['references'][0]['data']==d


def test_review_auth_and_read_only(client,assessment_payload):
    d=save(client,tracked(assessment_payload)).json(); path=CREATE+'/'+d['assessment_id']+'/measure-review'
    before=backup_snapshot(client.app.state.repository.db)
    assert client.get(path,headers={'X-Project-Key':'wrong'}).status_code==401
    assert client.get(path+'?version=99').status_code==404
    assert client.get(path).headers['cache-control']=='no-store'
    assert backup_snapshot(client.app.state.repository.db)==before
