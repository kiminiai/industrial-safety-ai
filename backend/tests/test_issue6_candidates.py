"""Synthetic contract/DB tests. These are NOT industrial relevance evaluations."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import APIRouter, Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.candidate_api import CandidateRequest, candidate_window, digest, install_candidate_routes
from app.checklist_handoff import (ChecklistDataset, ChecklistRun, Evidence, Judgment,
    JudgmentSet, inspect_checklist_handoff, load_private_json, main, run_from_candidate_snapshot)
from app.errors import DomainError

CORPUS = 'a' * 64
SOURCE = 'b' * 64
KEY = 'synthetic-only-project-key-0000000001'


def fixture_result(n=7):
    hits = []
    for i in range(n):
        doc_id = f'DOC-{i+1:05d}'
        refs = [{'source_id': f'SYN-{i}-{j}', 'source_row': i*2+j+2,
                 'record_id': f'rec-{i}-{j}', 'chunk_id': f'chunk-{i}-{j}',
                 'catalog_id': f'cat-{i}-{j}'} for j in range(2 if i == 0 else 1)]
        hits.append({'rank': i+1, 'document_id': doc_id, 'document_uid': CORPUS+':'+doc_id,
            'score': 10.0-i/10, 'metadata': {'risk_factor': f'가상 위험 {i}', 'work_step': '가상 운반',
                'accident_type': '시험', 'current_measure': None},
            'source_ids': [r['source_id'] for r in refs], 'source_records': refs,
            'source_count': len(refs), 'catalog_id': refs[0]['catalog_id'],
            'citation_chunk_id': refs[0]['chunk_id'],
            'evidence': {'chunk_id': refs[0]['chunk_id'], 'text': '합성 시험 근거'}})
    return {'items': hits, 'state': 'results' if hits else 'no_results',
        'search': {'engine': 'bm25', 'mode': 'B', 'corpus_sha256': CORPUS,
                   'source_sha256': SOURCE, 'analysis_commit': 'c'*40,
                   'retrieval_blob': 'd'*40, 'document_count': 30, 'quality_validated': False}}


def retrieve_fixture(query, limit):
    data = fixture_result()
    data['items'] = data['items'][:limit]
    return data


def snapshot():
    return candidate_window(CandidateRequest(query='가상 운반', scenario_id='S02'), retrieve_fixture)


def private_bundle():
    snap = snapshot()
    documents = [{'document_id': h['document_id'], 'metadata': h['metadata'],
                  'source_ids': h['source_ids'], 'source_records': h['source_records'],
                  'source_count': h['source_count']} for h in fixture_result()['items']]
    scenarios = []
    for sid, count in [('S01', 5), ('S02', 6), ('S03', 5)]:
        scenarios.append({'scenario_id': sid, 'query': '가상 운반',
            'reference_risks': [{'hazard_id': f'{sid}-H{i+1}', 'description': f'합성 평가 후보 {i}',
                                'evidence_candidates': [{'document_id': 'DOC-00001',
                                    'source_ids': ['SYN-0-0', 'SYN-0-1'], 'relation': 'indirect'}]}
                               for i in range(count)]})
    dataset = ChecklistDataset(dataset_id='synthetic-only', dataset_version='v1.0',
                               corpus_sha256=CORPUS, scenarios=scenarios)
    run = run_from_candidate_snapshot(snap, 'v1.0')
    labels = JudgmentSet(run_id=run.run_id, dataset_version='v1.0', corpus_sha256=CORPUS,
        judgments=[Judgment(result_id=x.result_id) for x in run.items])
    return dataset, run, labels, documents


def report(dataset=None, run=None, labels=None, docs=None):
    bundle = private_bundle()
    return inspect_checklist_handoff(dataset or bundle[0], run or bundle[1], labels or bundle[2], docs or bundle[3], CORPUS)


def test_candidate_counts_and_preserved_facts():
    output = snapshot()
    assert output['counts']['returned_document_count'] == 5
    assert output['counts']['returned_unique_source_record_count'] == 6
    assert output['counts']['retrieved_document_count'] == 7
    assert output['counts']['retrieved_unique_source_record_count'] == 8
    assert output['counts']['total_relevant_matches'] is None
    assert output['counts']['has_more_in_window'] is True
    assert output['items'][0]['metadata']['current_measure'] is None
    assert output['items'][0]['current_measures_verified'] is False
    assert output['items'][0]['relevance'] is None
    assert output['items'][0]['evidence_relation'] == 'unreviewed'
    assert output['result_stage'] == 'document_retrieval'


def test_exclusion_and_original_ranks():
    one = snapshot()
    req = CandidateRequest(query='가상 운반', exclude_document_uids=[x['document_uid'] for x in one['items']],
                           expected_search_fingerprint=one['search_fingerprint'])
    two = candidate_window(req, retrieve_fixture)
    assert [x['rank'] for x in two['items']] == [1, 2]
    assert [x['original_rank'] for x in two['items']] == [6, 7]
    assert two['counts']['unfilled_slots'] == 3
    assert two['counts']['remaining_in_window'] == 0
    assert all(x['document_uid'] not in req.exclude_document_uids for x in two['items'])


def test_snapshot_determinism_and_input_immutability():
    data = fixture_result(); before = copy.deepcopy(data)
    req = CandidateRequest(query='가상 운반')
    one = candidate_window(req, lambda *_: data)
    two = candidate_window(req, lambda *_: data)
    assert one == two and data == before
    body = dict(one); sha = body.pop('snapshot_id'); assert digest(body) == sha
    one['items'][0]['metadata']['risk_factor'] = 'changed copy'
    assert data == before


@pytest.mark.parametrize('kwargs', [dict(query=''), dict(query='  '), dict(query='a\x00'),
    dict(query='x'*10001), dict(query='\ud800'), dict(limit=0), dict(limit=21), dict(limit=True),
    dict(candidate_limit=2, limit=3), dict(candidate_limit=21), dict(candidate_limit=False),
    dict(exclude_document_uids=['DOC-00001']), dict(exclude_document_uids=[CORPUS+':DOC-00001']),
    dict(exclude_document_uids=[CORPUS+':DOC-00001']*2, expected_search_fingerprint='f'*64),
    dict(scenario_id='../S01'), dict(unapproved_model='hybrid')])
def test_bad_requests(kwargs):
    with pytest.raises((ValidationError, UnicodeError)):
        CandidateRequest(**({'query': 'test'} | kwargs))


def test_unknown_model_status_not_invented():
    with pytest.raises(DomainError) as exc:
        candidate_window(CandidateRequest(query='x'), lambda *_: {'items': [], 'search': None})
    assert exc.value.code == 'SEARCH_HANDOFF_REQUIRED'


@pytest.mark.parametrize('changed', ['mode', 'corpus_sha256', 'source_sha256', 'retrieval_blob'])
def test_model_and_corpus_conflict(changed):
    one = snapshot(); modified = fixture_result(); modified['search'][changed] = ('A' if changed == 'mode' else 'f'*64)
    with pytest.raises(DomainError) as exc:
        candidate_window(CandidateRequest(query='x', expected_search_fingerprint=one['search_fingerprint']), lambda *_: modified)
    assert exc.value.code == 'SEARCH_VERSION_CONFLICT'


def test_cross_corpus_exclusions_rejected():
    with pytest.raises(DomainError) as exc:
        candidate_window(CandidateRequest(query='x', exclude_document_uids=['f'*64+':DOC-00001'],
            expected_search_fingerprint=snapshot()['search_fingerprint']), retrieve_fixture)
    assert exc.value.status == 409


@pytest.mark.parametrize('field,value', [('source_count', 5), ('source_count', True), ('rank', 4),
    ('source_ids', ['fake']), ('document_uid', 'x'), ('citation_chunk_id', 'missing'),
    ('catalog_id', 'wrong'), ('score', float('nan'))])
def test_corrupt_references(field, value):
    data = fixture_result(); data['items'][0][field] = value
    with pytest.raises(DomainError) as exc:
        candidate_window(CandidateRequest(query='x'), lambda *_: data)
    assert exc.value.code == 'INVALID_CANDIDATE_OUTPUT'


def test_duplicate_document_rejected_and_identical_risk_not_regrouped():
    data = fixture_result(); data['items'][1] = copy.deepcopy(data['items'][0])
    with pytest.raises(DomainError): candidate_window(CandidateRequest(query='x'), lambda *_: data)
    data = fixture_result(); data['items'][1]['metadata']['risk_factor'] = data['items'][0]['metadata']['risk_factor']
    result = candidate_window(CandidateRequest(query='x'), lambda *_: data)
    assert len(result['items']) == 5 and result['semantic_dedup_applied'] is False


def test_empty_and_window_exhausted():
    zero = candidate_window(CandidateRequest(query='x'), lambda *_: fixture_result(0))
    assert zero['state'] == 'no_results' and zero['counts']['unfilled_slots'] == 5
    one = snapshot()
    empty = candidate_window(CandidateRequest(query='x', expected_search_fingerprint=one['search_fingerprint'],
        exclude_document_uids=[x['document_uid'] for x in fixture_result()['items']]), retrieve_fixture)
    assert empty['state'] == 'excluded_window'


def test_exception_does_not_disclose_source():
    def fail(*_): raise RuntimeError('private query token secret')
    with pytest.raises(DomainError) as exc: candidate_window(CandidateRequest(query='x'), fail)
    assert 'private' not in exc.value.message


def make_client(retrieve=retrieve_fixture):
    app = FastAPI()
    def guard(x_project_key: str | None = Header(default=None)):
        if x_project_key != KEY: raise DomainError('UNAUTHORIZED', 'key required', 401)
    @app.exception_handler(DomainError)
    def error(request, exc): return JSONResponse(status_code=exc.status, content={'code': exc.code})
    api = APIRouter(prefix='/api/v1', dependencies=[Depends(guard)])
    install_candidate_routes(api, retrieve); app.include_router(api)
    return TestClient(app)


def test_http_guard_openapi_cache_and_result():
    with make_client() as client:
        assert client.post('/api/v1/search/candidates', json={'query': 'x'}).status_code == 401
        response = client.post('/api/v1/search/candidates', json={'query': '가상 운반', 'scenario_id': 'S02'}, headers={'X-Project-Key': KEY})
        assert response.status_code == 200
        assert response.headers['Cache-Control'] == 'no-store'
        assert response.json()['counts']['returned_document_count'] == 5
        assert '/api/v1/search/candidates' in client.get('/openapi.json').json()['paths']
        assert client.post('/api/v1/search/candidates', json={'query': 'x','limit': True}, headers={'X-Project-Key': KEY}).status_code == 422


def test_three_scenarios_565_not_fixed_five():
    result = report()
    assert result['scenario_reference_counts'] == {'S01': 5, 'S02': 6, 'S03': 5}
    assert result['representative_risk_count'] == 16
    assert result['unjudged_relevance_count'] == 5
    assert result['performance_metrics_calculated'] is False
    assert result['direct_evidence_verified'] is False


def test_separate_labels_and_pending_not_zero():
    dataset, run, labels, docs = private_bundle()
    labels.judgments[0] = Judgment(result_id=run.items[0].result_id, label_status='pending')
    labels.judgments[1] = Judgment(result_id=run.items[1].result_id, label_status='judged', relevance=2,
        representative_match_status='judged', matched_hazard_ids=[], condition_alignment='mismatch', evidence_relation='indirect')
    before = labels.model_dump()
    result = inspect_checklist_handoff(dataset, run, labels, docs, CORPUS)
    assert result['relevance_counts'] == {'0': 0, '1': 0, '2': 1}
    assert result['pending_relevance_count'] == 1
    assert result['representative_matches_complete'] is False
    assert labels.model_dump() == before


@pytest.mark.parametrize('values', [dict(label_status='pending', relevance=0), dict(label_status='judged'),
    dict(label_status='judged', relevance=True), dict(label_status='judged', relevance=3),
    dict(matched_hazard_ids=['S02-H1']), dict(representative_match_status='judged', matched_hazard_ids=['H1','H1'])])
def test_judgment_invalid(values):
    with pytest.raises(ValidationError): Judgment(result_id='result', **values)


@pytest.mark.parametrize('part,field,value', [('dataset','corpus_sha256','c'*64), ('run','dataset_version','v2'),
    ('labels','run_id','wrong'), ('run','query_sha256','c'*64), ('run','scenario_id','S04')])
def test_version_validation(part,field,value):
    d,r,j,docs = private_bundle(); obj={'dataset':d,'run':r,'labels':j}[part]
    setattr(obj,field,value)
    with pytest.raises(ValueError): inspect_checklist_handoff(d,r,j,docs,CORPUS)


def test_source_identity_and_source_missing():
    d,r,j,docs = private_bundle()
    r.items[0].evidence[0].source_ids=['wrong']
    with pytest.raises(ValueError, match='SOURCE_ID_MISMATCH'): inspect_checklist_handoff(d,r,j,docs,CORPUS)
    d,r,j,docs = private_bundle(); docs.pop(0)
    with pytest.raises(ValueError, match='UNKNOWN_DOCUMENT'): inspect_checklist_handoff(d,r,j,docs,CORPUS)


def test_no_cross_scenario_matches_or_unknown_result():
    d,r,j,docs = private_bundle()
    j.judgments[0]=Judgment(result_id=r.items[0].result_id, representative_match_status='judged', matched_hazard_ids=['S01-H1'])
    with pytest.raises(ValueError): inspect_checklist_handoff(d,r,j,docs,CORPUS)
    j.judgments[0]=Judgment(result_id='unknown')
    with pytest.raises(ValueError): inspect_checklist_handoff(d,r,j,docs,CORPUS)


def test_document_retrieval_cannot_rewrite_original_text():
    d,r,j,docs=private_bundle();r.items[0].risk_text='different meaning'
    with pytest.raises(ValueError,match='DOCUMENT_TEXT_MISMATCH'):inspect_checklist_handoff(d,r,j,docs,CORPUS)


def test_final_checklist_is_explicit_and_does_not_change_baseline():
    d,r,j,docs = private_bundle()
    r.result_stage = 'final_checklist'; r.postprocessing_version='analyst-v1';r.items[0].risk_text='평가용 재서술 합성 문구'
    result=inspect_checklist_handoff(d,r,j,docs,CORPUS)
    assert result['result_stage']=='final_checklist' and result['serving_changed'] is False


def test_frozen_candidate_is_not_accepted():
    dataset=private_bundle()[0].model_dump();dataset['status']='frozen'
    with pytest.raises(ValidationError):ChecklistDataset.model_validate(dataset)
    dataset['review_status']='team_reviewed'
    assert ChecklistDataset.model_validate(dataset).status=='frozen'


def test_snapshot_tampering_and_paginated_evaluation_rejected():
    one=snapshot(); one['items'][0]['metadata']['risk_factor']='changed'
    with pytest.raises(ValueError,match='SNAPSHOT'):run_from_candidate_snapshot(one,'v1')
    one=snapshot();req=CandidateRequest(query='x',scenario_id='S02',exclude_document_uids=[one['items'][0]['document_uid']],expected_search_fingerprint=one['search_fingerprint'])
    two=candidate_window(req,retrieve_fixture)
    with pytest.raises(ValueError,match='FIRST_WINDOW'):run_from_candidate_snapshot(two,'v1')


@pytest.mark.parametrize('raw',[b'{"x":1,"x":2}',b'{"x":NaN}',b'[]',b'{}\xff',b'{"x":"\\ud800"}'])
def test_bad_private_json(tmp_path,raw):
    p=tmp_path/'data.json';p.write_bytes(raw)
    with pytest.raises((ValueError,UnicodeError)):load_private_json(p)


def test_cli_private_files_unchanged_and_no_private_text_in_summary(tmp_path,capsys):
    d,r,j,docs=private_bundle()
    corpus='\n'.join(json.dumps(x,ensure_ascii=False) for x in docs).encode()
    sha=hashlib.sha256(corpus).hexdigest()
    for obj in (d,r,j):obj.corpus_sha256=sha
    paths={}
    for name,obj in [('dataset',d),('run',r),('judgments',j)]:
        p=tmp_path/(name+'.json');p.write_text(obj.model_dump_json(), encoding='utf-8');paths[name]=p
    paths['documents']=tmp_path/'documents.jsonl';paths['documents'].write_bytes(corpus)
    before={k:p.read_bytes() for k,p in paths.items()}
    args=[a for k,p in paths.items() for a in ('--'+k,str(p))]
    assert main(args)==0
    out=capsys.readouterr().out
    assert '가상 운반' not in out and '합성 평가 후보' not in out
    assert all(p.read_bytes()==before[k] for k,p in paths.items())
    paths['documents'].write_text('invalid private original', encoding='utf-8')
    assert main(args)==2
    assert 'private original' not in capsys.readouterr().out


def test_real_adapter_db_provenance(tmp_path):
    """Actual backend adapter/SQL repo, injected deterministic ranking (not BM25)."""
    from app.analysis_search import AnalysisBM25Search, FIELDS
    from app.db import Database
    from app.ingest import HEADERS, ingest
    from app.repository import Repository
    from app.search_service import retrieve
    rows=[dict(zip(HEADERS,[f'SYN-{i}',f'가상 작업 {i}',f'가상 위험 {i}','가상 유형',None,None,'미평가',None])) for i in range(4)]
    source_hash=hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    docs=[]
    for i,row in enumerate(rows):
        meta={en:row[kr] for en,kr in FIELDS.items()};meta['source_type']='company_risk_assessment'
        docs.append({'document_id':f'DOC-{i+1:05d}','metadata':meta,'source_ids':[row['관리번호']],
            'source_count':1,'source_records':[{'source_id':row['관리번호'],'source_row':i+2}],
            'search_text_work':f"작업 단계: {meta['work_step']}",
            'search_text_work_risk':f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}"})
    class Ranked:
        def __init__(self,documents,mode):self.docs=documents
        def search(self,query,top_k):return [{'document_id':x['document_id'],'metadata':x['metadata'],'source_ids':x['source_ids'],'score':1.0} for x in self.docs[:top_k]]
    db=Database.for_test(tmp_path/'fixture.sqlite3');db.initialize();repo=Repository(db)
    ingest(db,{'source_name':'synthetic.xlsx','sheet_name':'synthetic','sha256':source_hash,'headers':HEADERS,'records':rows})
    search=AnalysisBM25Search(repo,documents=docs,source_sha256=source_hash,corpus_sha256=CORPUS,retriever_factory=Ranked,mode='B')
    before=repo.summary()
    result=candidate_window(CandidateRequest(query='가상',scenario_id='S02'),lambda q,k:retrieve(repo,search,q,k))
    assert result['counts']['returned_document_count']==4
    assert result['counts']['unfilled_slots']==1
    for item in result['items']:
        for ref in item['source_records']:
            assert repo.chunk(ref['chunk_id'])['chunk_id']==ref['chunk_id']
    assert repo.summary()==before
    db.close()


@pytest.mark.parametrize('name', ['BAAI/bge-m3', 'intfloat/multilingual-e5-small', 'bm25-B', 'Hybrid-RRF'])
def test_analysis_model_names(name):
    run = private_bundle()[1].model_dump(); run['model_name'] = name
    assert ChecklistRun.model_validate(run).model_name == name
