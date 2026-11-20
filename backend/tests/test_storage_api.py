import copy
from concurrent.futures import ThreadPoolExecutor
import json
from app.db import Database
from app.repository import Repository
from app.models import AssessmentInput, AssessmentUpdate
from app.errors import DomainError
from app.main import create_app
from fastapi.testclient import TestClient
import pytest
from conftest import KEY

CREATE='/api/v1/assessments'

def save(client,payload,key='create-test-001'):
    return client.post(CREATE,json=payload,headers={'Idempotency-Key':key})

def for_update(data):
    return {'site_id':data['site_id'],'title':data['title'],'assessment_date':data['assessment_date'],
            'document_state':data['document_state'],'expected_version':data['version'],
            'tasks':[{'task_id':t['task_id'],'name':t['name'],'description':t['description'],'conditions':t['conditions'],
                      'risk_items':[{k:r[k] for k in ['risk_item_id','catalog_id','origin_run_id','hazard','current_measures',
                         'current_risk_level','expected_risk_level','assignee_name','assignee_department','due_date','completed_date']}
                         | {'measures':[{'text':m['text']} for m in r['measures']]} for r in t['risk_items']]}
                      for t in data['tasks']]}

def test_health_and_auth(client):
    assert client.get('/health').status_code==200
    assert client.get('/api/v1/hazards',headers={'X-Project-Key':'wrong'}).status_code==401

def test_empty_and_populated_listing(client):
    assert client.get('/api/v1/assessments').json()['total']==0
    result=client.get('/api/v1/hazards?limit=1&offset=1').json()
    assert result['total']==2 and len(result['items'])==1
    assert client.get('/api/v1/hazards?work_step=없는작업').json()['items']==[]

def test_no_sql_injection(client):
    assert client.get('/api/v1/hazards',params={'work_step':"' OR 1=1--"}).json()['items']==[]
    assert client.get('/api/v1/data/summary').json()['source_records']==2

def test_catalog_and_source(client):
    cat=client.get('/api/v1/hazards').json()['items'][0]
    result=client.get('/api/v1/hazards/'+cat['catalog_id']).json()
    source=client.get('/api/v1/sources/chunks/'+result['chunk_id']).json()
    assert source['source_name']=='synthetic-test-fixture.xlsx'
    assert source['source_row']>=2 and source['usage_scope']=='local_only_pending_enterprise_approval'
    assert client.get('/api/v1/sources/chunks/missing').status_code==404

def test_roundtrip_nulls_and_snapshots(client,assessment_payload):
    res=save(client,assessment_payload)
    assert res.status_code==201,res.text
    result=res.json(); aid=result['assessment_id']
    assert client.get(CREATE+'/'+aid).json()==result
    risk=result['tasks'][0]['risk_items'][0]
    assert risk['completed_date'] is None and risk['current_risk_level'] is None
    assert risk['current_measures'] is None
    assert client.get(CREATE+'/'+aid+'/revisions/1').json()==result
    assert len(client.get(CREATE+'/'+aid+'/revisions').json()['items'])==1


def test_multiple_risk_owners_and_dates_remain_independent_across_revisions(client, assessment_payload):
    """One risk edit must not overwrite another risk's owner or planned date."""
    template = copy.deepcopy(assessment_payload['tasks'][0])
    base_risk = copy.deepcopy(template['risk_items'][0])
    payload = copy.deepcopy(assessment_payload)
    payload['tasks'] = []
    expected = []
    sequence = 0
    for task_number, risk_count in enumerate((5, 2)):
        task = copy.deepcopy(template)
        task['name'] = f'synthetic-task-{task_number}'
        task['risk_items'] = []
        for _ in range(risk_count):
            sequence += 1
            risk = copy.deepcopy(base_risk)
            risk.update(hazard=f'synthetic-hazard-{sequence}',
                        assignee_name=f'synthetic-owner-{sequence}',
                        assignee_department=f'synthetic-team-{task_number}',
                        due_date=f'2026-11-{20+sequence:02d}', completed_date=None)
            task['risk_items'].append(risk)
            expected.append((risk['hazard'], risk['assignee_name'], risk['assignee_department'],
                             risk['due_date'], risk['completed_date']))
        payload['tasks'].append(task)
    first = save(client, payload, key='seven-risk-owners-0001').json()
    aid = first['assessment_id']
    def values(document):
        return [(r['hazard'], r['assignee_name'], r['assignee_department'], r['due_date'], r['completed_date'])
                for task in document['tasks'] for r in task['risk_items']]
    assert values(client.get(CREATE+'/'+aid).json()) == expected
    changed = for_update(first)
    changed['tasks'][0]['risk_items'][2].update(assignee_name='synthetic-reassigned-owner',
                                              due_date='2026-12-01', completed_date='2026-11-30')
    response = client.put(CREATE+'/'+aid, json=changed,
                          headers={'Idempotency-Key':'seven-risk-owners-0002'})
    assert response.status_code == 200, response.text
    second = response.json()
    expected_second = list(expected)
    expected_second[2] = (expected[2][0], 'synthetic-reassigned-owner', expected[2][2], '2026-12-01', '2026-11-30')
    assert values(second) == expected_second
    assert values(client.get(CREATE+'/'+aid+'/revisions/1').json()) == expected
    assert values(client.get(CREATE+'/'+aid+'/revisions/2').json()) == expected_second
    fresh = create_app(database=Database.for_test(client.app.state.repository.db.path), api_key=KEY)
    with TestClient(fresh, headers={'X-Project-Key':KEY}) as restarted:
        assert values(restarted.get(CREATE+'/'+aid).json()) == expected_second
        assert values(restarted.get(CREATE+'/'+aid+'/revisions/1').json()) == expected

def test_idempotency(client,assessment_payload):
    a=save(client,assessment_payload); b=save(client,assessment_payload)
    assert a.json()==b.json()
    changed=copy.deepcopy(assessment_payload); changed['title']='다른 제목'
    assert save(client,changed).status_code==409
    assert client.get(CREATE).json()['total']==1

def test_missing_key(client,assessment_payload):
    assert client.post(CREATE,json=assessment_payload).status_code==422

def test_update_and_stale_write(client,assessment_payload):
    first=save(client,assessment_payload).json(); aid=first['assessment_id']
    payload=for_update(first); payload['title']='수정 제목'
    response=client.put(CREATE+'/'+aid,json=payload,headers={'Idempotency-Key':'update-0001'})
    assert response.status_code==200,response.text
    second=response.json(); assert second['version']==2 and second['title']=='수정 제목'
    assert second['tasks'][0]['task_id']==first['tasks'][0]['task_id']
    assert second['tasks'][0]['risk_items'][0]['risk_item_id']==first['tasks'][0]['risk_items'][0]['risk_item_id']
    replay=client.put(CREATE+'/'+aid,json=payload,headers={'Idempotency-Key':'update-0001'})
    assert replay.json()==second
    conflict=client.put(CREATE+'/'+aid,json=payload,headers={'Idempotency-Key':'update-0002'})
    assert conflict.status_code==409 and conflict.json()['error']['code']=='VERSION_CONFLICT'
    assert client.get(CREATE+'/'+aid+'/revisions/1').json()['title']==first['title']

def test_invalid_reference_atomic(client,assessment_payload):
    assessment_payload['tasks'][0]['risk_items'][0]['catalog_id']='missing'
    response=save(client,assessment_payload)
    assert response.status_code==422
    assert client.get(CREATE).json()['total']==0
    repo=client.app.state.repository
    with repo.db.session() as c:
        assert c.execute('SELECT count(*) FROM idempotency_keys').fetchone()[0]==0

def test_foreign_task_cannot_be_adopted(client,assessment_payload):
    first=save(client,assessment_payload,'first-0001').json()
    second=save(client,assessment_payload,'second-001').json()
    bad=for_update(first); bad['tasks'][0]['task_id']=second['tasks'][0]['task_id']
    response=client.put(CREATE+'/'+first['assessment_id'],json=bad,headers={'Idempotency-Key':'invalid-001'})
    assert response.status_code==422
    assert client.get(CREATE+'/'+first['assessment_id']).json()['version']==1

def test_partial_draft_allowed_saved_empty_rejected(client,assessment_payload):
    assessment_payload.update(document_state='draft',tasks=[])
    assert save(client,assessment_payload).status_code==201
    assessment_payload.update(document_state='saved')
    assert save(client,assessment_payload,'create-test-002').status_code==422

def test_remove_risk_with_attachment_is_blocked(client,assessment_payload):
    first=save(client,assessment_payload).json(); risk=first['tasks'][0]['risk_items'][0]
    with client.app.state.repository.db.session(write=True) as c:
        c.execute('INSERT INTO risk_photos VALUES(?,?,?,?,?,?,?)',
                  ('photo-synthetic',risk['risk_item_id'],'before','private/synthetic','synthetic.png','image/png',1))
    payload=for_update(first); payload['document_state']='draft'; payload['tasks']=[]
    response=client.put(CREATE+'/'+first['assessment_id'],json=payload,headers={'Idempotency-Key':'remove-0001'})
    assert response.status_code==409
    assert client.get(CREATE+'/'+first['assessment_id']).json()==first

def test_risk_removal_with_history(client,assessment_payload):
    first=save(client,assessment_payload).json(); payload=for_update(first)
    payload.update(document_state='draft',tasks=[])
    response=client.put(CREATE+'/'+first['assessment_id'],json=payload,headers={'Idempotency-Key':'remove-0001'})
    assert response.status_code==200 and response.json()['tasks']==[]
    assert client.get(CREATE+'/'+first['assessment_id']+'/revisions/1').json()['tasks']

@pytest.mark.parametrize('patch',[
    {'title':'   '},{'document_state':'approved'},{'unexpected':True},{'assessment_date':'2026-02-31'},
    {'site_id':'missing'},
])
def test_invalid_inputs(client,assessment_payload,patch):
    assessment_payload.update(patch)
    assert save(client,assessment_payload).status_code==422

@pytest.mark.parametrize('query',['limit=0','limit=101','offset=-1'])
def test_pagination_limits(client,query):
    assert client.get('/api/v1/hazards?'+query).status_code==422

def test_unknown_ai_origin_rejected(client,assessment_payload):
    assessment_payload['tasks'][0]['risk_items'][0]['origin_run_id']='run_nonexistent'
    assert save(client,assessment_payload).status_code==422

def test_restart_keeps_saved_data(client,assessment_payload):
    result=save(client,assessment_payload).json()
    fresh=create_app(database=Database.for_test(client.app.state.repository.db.path),api_key=KEY)
    with TestClient(fresh,headers={'X-Project-Key':KEY}) as restarted:
        assert restarted.get(CREATE+'/'+result['assessment_id']).json()==result
        assert restarted.get('/api/v1/data/summary').json()['source_records']==2

def test_parallel_writes_one_conflicts(client,assessment_payload):
    first=save(client,assessment_payload).json(); payload=for_update(first)
    repo=client.app.state.repository
    def update(n):
        try:
            return repo.save(AssessmentUpdate.model_validate(payload|{'title':f'변경{n}'}),f'parallel-{n}',first['assessment_id'])['version']
        except DomainError as exc: return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        result=list(pool.map(update,[1,2]))
    assert sorted(map(str,result))==['2','VERSION_CONFLICT']

def test_unconfigured_features_are_not_fake_success(client):
    caps=client.get('/api/v1/capabilities').json()
    assert caps['search_connected'] is False and caps['model_connected'] is False
    assert client.get('/api/v1/search?q=가상').status_code==503
    assert client.post('/api/v1/drafts',json={'work_text':'가상 작업'}).status_code==503
    assert client.get('/api/v1/tbm').status_code==404

def test_missing_token_configuration(tmp_path):
    with pytest.raises(RuntimeError): create_app(database=Database.for_test(tmp_path/'x.db'),api_key='short')
