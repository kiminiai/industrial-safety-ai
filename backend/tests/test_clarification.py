"""Synthetic contract tests. No safety/semantic accuracy claims."""
import copy
import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event
from app import tables as t
from app.clarification import (ClarificationRequest, RefinedSearchRequest, WorkContext,
                               clarify, context_record, effective_query, source_check)
from app.errors import DomainError
from app.main import create_app
from app.search_service import retrieve
from conftest import KEY
from test_analysis_handoff import handoff

BASE = {'work_text': '  가상 창고에서 물품을 이동합니다.  '}


def answer(field='equipment', status='provided', value='가상 수동 운반 대차'):
    return {'field': field, 'status': status, 'value': value}


def test_original_text_preserved_and_facts_separate():
    data = WorkContext(**BASE, answers=[answer()])
    result = context_record(data)
    assert result['original_work_text'] == BASE['work_text']
    assert result['provenance'] == 'user_supplied_not_source_document'
    assert result['effective_query'].endswith('사용 장비 또는 운반 방법: 가상 수동 운반 대차')
    assert result['query_sha256'] == hashlib.sha256(result['effective_query'].encode()).hexdigest()


@pytest.mark.parametrize('status', ['unknown', 'not_applicable'])
def test_unknown_not_used_as_search_terms(status):
    data = WorkContext(**BASE, answers=[answer(status=status, value=None)])
    record = context_record(data)
    assert record['effective_query'] == BASE['work_text'].strip()
    assert record[status + '_fields'] == ['equipment']
    assert record['context_sha256'] != context_record(WorkContext(**BASE))['context_sha256']


def test_answer_order_does_not_change_query():
    answers = [answer(), answer('work_location', value='가상 실내')]
    a = context_record(WorkContext(**BASE, answers=answers))
    b = context_record(WorkContext(**BASE, answers=answers[::-1]))
    assert a == b


@pytest.mark.parametrize('payload', [
    {'work_text': ''}, {'work_text': '  '}, {'work_text': 'a'*7001},
    {'work_text': '\ud800'}, {'work_text': 'a\x00b'},
    {**BASE, 'answers': [answer(), answer()]},
    {**BASE, 'answers': [answer(value='  ')]},
    {**BASE, 'answers': [answer(value='모름')]},
    {**BASE, 'answers': [answer(status='unknown', value='가상')]},
    {**BASE, 'answers': [answer(status='not_applicable', value='')]},
    {**BASE, 'answers': [answer(value='\ud800')]},
    {**BASE, 'answers': [answer(value='x'*1001)]},
    {**BASE, 'answers': [answer(field='danger_score')]},
    {**BASE, 'unexpected': 1},
    {**BASE, 'work_text': 'a'*7000, 'answers': [answer(f, value='b'*1000) for f in ('equipment', 'work_method', 'work_location', 'work_conditions')]},
])
def test_invalid_context(payload):
    with pytest.raises(ValidationError):
        WorkContext.model_validate(payload)


@pytest.mark.parametrize('field', ['equipment', 'work_method', 'work_location', 'work_conditions'])
def test_question_targets_known_fields_only(client, field):
    payload = {**BASE, 'requested_fields': [field]}
    before = client.app.state.repository.summary()
    r = client.post('/api/v1/search/clarify', json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['user_questions'][0]['field'] == field
    assert body['categories'] == ['user_information_needed']
    assert body['relevance_assessed'] is False and body['source_modified'] is False
    assert client.app.state.repository.summary() == before


@pytest.mark.parametrize('status,value', [('provided','가상장비'), ('unknown',None), ('not_applicable',None)])
def test_already_answered_field_not_asked_again(client, status, value):
    r = client.post('/api/v1/search/clarify', json={**BASE, 'requested_fields':['equipment'],
             'answers':[answer(status=status,value=value)]})
    assert r.status_code == 200
    assert r.json()['user_questions'] == []
    if status == 'unknown':
        assert r.json()['categories'] == ['user_information_still_unknown']


def test_question_limit_and_remaining_fields(client):
    r = client.post('/api/v1/search/clarify', json={**BASE, 'requested_fields':list(('equipment','work_method','work_location','work_conditions')), 'max_questions':2})
    assert len(r.json()['user_questions']) == 2
    assert r.json()['remaining_requested_fields'] == ['work_location','work_conditions']


def test_no_automatic_nlp_or_invented_questions(client):
    r = client.post('/api/v1/search/clarify', json=BASE)
    assert r.status_code == 200
    assert r.json()['user_questions'] == [] and r.json()['source_checks'] == []


@pytest.mark.parametrize('payload', [
    {**BASE, 'requested_fields':['equipment','equipment']},
    {**BASE, 'requested_fields':['made_up']},
    {**BASE, 'catalog_ids':['x','x']},
    {**BASE, 'catalog_ids':['x']*11},
    {**BASE, 'max_questions': True}, {**BASE, 'max_questions':0}, {**BASE, 'max_questions':4},
])
def test_clarification_input_rejected(client,payload):
    assert client.post('/api/v1/search/clarify',json=payload).status_code == 422


def test_missing_source_never_invented(client):
    r=client.post('/api/v1/search/clarify',json={**BASE,'catalog_ids':['not-a-source']})
    assert r.status_code==404


def test_source_gap_separate_from_user_gap(client):
    repo=client.app.state.repository
    cat=repo.catalog()['items'][0]
    wording='가상작업 중 작업 환경의 일시적 변화로 작업자 부상 위험'
    with repo.db.session(write=True) as conn:
        conn.execute(t.hazard_catalog.update().where(t.hazard_catalog.c.catalog_id==cat['catalog_id']).values(hazard=wording))
    payload={**BASE,'catalog_ids':[cat['catalog_id']],'requested_fields':['equipment']}
    before=copy.deepcopy(repo.catalog_item(cat['catalog_id']))
    result=client.post('/api/v1/search/clarify',json=payload).json()
    assert set(result['categories'])=={'user_information_needed','source_information_needed'}
    check=result['source_checks'][0]
    assert check['question_for']=='source_owner' and check['relevance']=='not_assessed'
    assert check['original_hazard']==wording and result['ranking_changed'] is False
    payload['answers']=[answer()]
    after=client.post('/api/v1/search/clarify',json=payload).json()
    assert after['user_questions']==[]
    assert after['source_checks']==result['source_checks']
    assert repo.catalog_item(cat['catalog_id'])==before


def test_no_pattern_match_is_not_reviewed_not_relevant(client):
    cid=client.app.state.repository.catalog()['items'][0]['catalog_id']
    check=client.post('/api/v1/search/clarify',json={**BASE,'catalog_ids':[cid]}).json()['source_checks'][0]
    assert check['status']=='not_reviewed' and check['relevance']=='not_assessed'
    assert check['question'] is None


def test_refinement_with_disabled_search_is_not_fake_success(client):
    r=client.post('/api/v1/search/refine',json={**BASE,'answers':[answer()]})
    assert r.status_code==503


class SearchStub:
    def __init__(self,hits): self.hits=hits; self.queries=[]
    def search(self,q,limit): self.queries.append((q,limit)); return self.hits[:limit]


def test_refine_round_trip_and_existing_get_preserved(client):
    repo=client.app.state.repository
    chunks=repo.chunks([r['chunk_id'] for r in repo.catalog()['items']])
    stub=SearchStub([{'chunk_id':c['chunk_id']} for c in chunks])
    app=create_app(database=repo.db,api_key=KEY,search_provider=stub)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        old=c.get('/api/v1/search',params={'q':'가상'}).json()
        r=c.post('/api/v1/search/refine',json={**BASE,'answers':[answer()], 'limit':2})
        assert r.status_code==200, r.text
        body=r.json()
        assert body['items']==old['items']
        assert body['request_context']['original_work_text']==BASE['work_text']
        assert stub.queries[-1]==(body['request_context']['effective_query'],2)
        assert 'request_context' not in old
        assert c.post('/api/v1/search/clarify',json=BASE,headers={'X-Project-Key':'bad'}).status_code==401
        assert c.post('/api/v1/search/refine',json=BASE,headers={'X-Project-Key':'bad'}).status_code==401


@pytest.mark.parametrize('limit',[0,21,True,'5'])
def test_refine_limit_strict(client,limit):
    assert client.post('/api/v1/search/refine',json={**BASE,'limit':limit}).status_code==422


def test_search_source_query_batched(client):
    repo=client.app.state.repository
    stub=SearchStub([{'chunk_id':r['chunk_id']} for r in repo.catalog()['items']])
    calls=[]
    def capture(conn,cursor,statement,params,context,many):
        if statement.lstrip().upper().startswith('SELECT'): calls.append(statement)
    event.listen(repo.db.engine,'before_cursor_execute',capture)
    try:
        result=retrieve(repo,stub,'가상',5)
        assert len(result['items'])==2 and len(calls)==1
    finally:
        event.remove(repo.db.engine,'before_cursor_execute',capture)


@pytest.mark.parametrize('hits', [None, {}, [None], [{}], [{'chunk_id':None}], [{'chunk_id':''}]])
def test_bad_provider_output_rejected(client,hits):
    class Bad:
        def search(self,*args): return hits
    with pytest.raises(DomainError) as exc: retrieve(client.app.state.repository,Bad(),'가상',5)
    assert exc.value.code=='INVALID_SEARCH_OUTPUT'


def test_too_many_hits_not_silently_sliced(client):
    class Bad:
        def search(self,*args): return [{'chunk_id':'x'}]*6
    with pytest.raises(DomainError) as exc: retrieve(client.app.state.repository,Bad(),'가상',5)
    assert exc.value.code=='INVALID_SEARCH_OUTPUT'


def test_no_results_never_means_safe(client):
    result=retrieve(client.app.state.repository,SearchStub([]),'가상',5)
    assert result['state']=='no_results'
    assert '안전성 판단이 아닙니다' in result['notice']


def test_invalid_ref_response_is_atomic(client):
    repo=client.app.state.repository
    valid=repo.catalog()['items'][0]['chunk_id']
    with pytest.raises(DomainError) as exc:
        retrieve(repo,SearchStub([{'chunk_id':valid},{'chunk_id':'missing'}]),'가상',5)
    assert exc.value.code=='INVALID_SEARCH_REFERENCE'


def test_openapi_has_new_requests(client):
    schema=client.get('/openapi.json').json()
    for path in ['/api/v1/search/clarify','/api/v1/search/refine']:
        assert 'requestBody' in schema['paths'][path]['post']


@pytest.mark.parametrize('source_id',['  ', ' id', 'id ', '\ud800', 'a\x00b'])
def test_malformed_source_id_is_validation_error(source_id):
    with pytest.raises(ValidationError):
        ClarificationRequest(**BASE,catalog_ids=[source_id])


def test_source_id_is_not_sql(client):
    assert client.post('/api/v1/search/clarify',json={**BASE,'catalog_ids':["' OR 1=1--"]}).status_code==404
    assert client.app.state.repository.summary()['source_records']==2


def test_advisory_capability_not_automatic_judgment(client):
    caps=client.get('/api/v1/capabilities').json()
    assert caps['clarification']['stateless'] is True
    assert caps['clarification']['automatic_relevance'] is False
    assert caps['automatic_risk_verdict'] is False


def test_bm25_metadata_and_all_sources_survive_refinement(handoff):
    from test_analysis_handoff import make
    repo=handoff[0];search=make(handoff)
    with TestClient(create_app(database=repo.db,api_key=KEY,search_provider=search),headers={'X-Project-Key':KEY}) as client:
        old=client.get('/api/v1/search?q=가상&limit=1').json()
        new=client.post('/api/v1/search/refine',json={**BASE,'answers':[answer()],'limit':1}).json()
        assert new['items']==old['items']
        assert new['items'][0]['source_count']==2
        assert new['search']['quality_validated'] is False


def test_response_contract_is_documented(client):
    doc=client.get('/openapi.json').json()
    for path,model in [('/api/v1/search/clarify','ClarificationResponse'),('/api/v1/search/refine','RefinedSearchResponse')]:
        shape=doc['paths'][path]['post']['responses']['200']['content']['application/json']['schema']
        assert shape['$ref'].endswith('/'+model)
    assert doc['components']['schemas']['SourceCheck']['properties']['relevance']['const']=='not_assessed'
