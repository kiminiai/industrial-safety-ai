"""Synthetic E5 boundary tests; no actual embedding/relevance claim."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import types
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.analysis_search import FIELDS, normalized, load_analysis_module, search_from_env
from app.e5_search import AnalysisE5Search, GROUP_BLOB, reviewed_module, verify_model
from app.risk_candidate_api import RiskCandidateRequest, risk_candidates
from app.db import Database
from app.ingest import HEADERS, ingest
from app.main import create_app
from app.repository import Repository
from app.errors import DomainError
from conftest import KEY

@pytest.fixture
def bundle(tmp_path):
    rows=[]
    for i in range(9):
        risk='가상 충돌' if i<3 else f'가상 위험 {i}'
        if i==1:risk='가상  충돌'
        rows.append(dict(zip(HEADERS,[f'SYN-{i}',f'가상 작업 {i}',risk,'시험',
                         f'문서 {i} 현재조치',f'문서 {i} 제안','미평가',None])))
    sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
    db=Database.for_test(tmp_path/'e5.sqlite3');db.initialize()
    ingest(db,dict(source_name='synthetic.xlsx',sheet_name='synthetic',sha256=sha,headers=HEADERS,records=rows))
    docs=[]
    for i,row in enumerate(rows):
        meta={en:normalized(row[kr]) for en,kr in FIELDS.items()}
        meta['source_type']='company_risk_assessment'
        docs.append(dict(document_id=f'DOC-{i+1:05d}',metadata=meta,
            search_text_work=f"작업 단계: {meta['work_step']}",
            search_text_work_risk=f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}",
            source_ids=[row['관리번호']],source_records=[dict(source_id=row['관리번호'],source_row=i+2)],source_count=1))
    yield Repository(db),docs,sha
    db.close()

def synthetic_group(results,top_k=5):
    # Test double; actual pinned analyst grouping parity is checked separately below.
    groups={}
    for rank,item in enumerate(results,1):
        key=' '.join(item['metadata']['risk_factor'].split())
        group=groups.setdefault(key,dict(risk_factor=item['metadata']['risk_factor'],
          representative_document_id=item['document_id'],first_rank=rank,source_ids=[],supporting_documents=[]))
        group['source_ids']+=item['source_ids']
        group['supporting_documents'].append(dict(document_id=item['document_id']))
    return list(groups.values())[:top_k]

class Retriever:
    def __init__(self,docs,mode):
        assert mode=='B'
        self.docs=docs;self.embeddings=np.zeros((len(docs),384),dtype=np.float32)
        self.embeddings[:,0]=1
    def search(self,query,top_k):
        if query=='empty':return []
        return [dict(document_id=d['document_id'],metadata=d['metadata'],source_ids=d['source_ids'],score=.9-i/10)
                for i,d in enumerate(self.docs[:top_k])]

def provider(bundle,**kw):
    repo,docs,sha=bundle
    return AnalysisE5Search(repo,documents=docs,source_sha256=sha,retriever_factory=kw.get('factory',Retriever),
        aggregate=kw.get('aggregate',synthetic_group),model_manifest_sha256='a'*64,corpus_sha256='b'*64)

def test_top20_group5_preserves_separate_measures_and_all_source_links(bundle):
    repo,_,_=bundle;p=provider(bundle)
    output=risk_candidates(repo,p,RiskCandidateRequest(query='가상'))
    assert output['counts']==dict(raw_retrieved_documents=9,unique_risks_in_pool=7,returned_candidates=5,raw_pool_k=20,candidate_top_k=5)
    first=output['items'][0]
    assert first['metadata']['current_measure']=='문서 0 현재조치'
    assert [d['metadata']['current_measure'] for d in first['supporting_documents']]==[f'문서 {i} 현재조치' for i in range(3)]
    assert first['source_ids']==['SYN-0'] and first['group_source_ids']==['SYN-0','SYN-1','SYN-2']
    assert first['group_source_count']==3
    for d in first['supporting_documents']:
        assert d['citation_chunk_id']==d['source_records'][0]['chunk_id']==d['evidence']['chunk_id']
        assert d['catalog_id']==d['source_records'][0]['catalog_id']
    assert [x['first_rank'] for x in output['items']]==[1,4,5,6,7]
    assert output['quality_validated'] is False and output['semantic_dedup_applied'] is False
    first['supporting_documents'][0]['metadata']['current_measure']='changed'
    assert p.search('가상',1)[0]['metadata']['current_measure']=='문서 0 현재조치'

@pytest.mark.parametrize('score',[-1,-.2,0,.5,1])
def test_cosine_accepts_negative_zero(bundle,score):
    p=provider(bundle);hit=p.retriever.search('x',1)[0]
    p.retriever.search=lambda **kw:[hit|dict(score=score)]
    assert p.search('x',1)[0]['score']==score

@pytest.mark.parametrize('change',[dict(score=True),dict(score=float('nan')),dict(score=1.5),dict(document_id=[]),dict(document_id='DOC-99999'),dict(source_ids=['foreign'])])
def test_invalid_dense_result_rejected(bundle,change):
    p=provider(bundle);hit=p.retriever.search('x',1)[0]
    p.retriever.search=lambda **kw:[hit|change]
    with pytest.raises(DomainError):p.search('x',1)

@pytest.mark.parametrize('shape',[(9,20),(8,384),(9,384)])
def test_bad_embedding_cache_rejected(bundle,shape):
    class Invalid(Retriever):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw);self.embeddings=np.zeros(shape)
    with pytest.raises(DomainError) as exc:provider(bundle,factory=Invalid)
    assert exc.value.code=='E5_CACHE_INVALID'

def test_fingerprint_conflict_before_inference_and_no_results(bundle):
    repo,_,_=bundle;p=provider(bundle)
    first=risk_candidates(repo,p,RiskCandidateRequest(query='empty'))
    assert first['items']==[]
    p.retriever.search=lambda **kw:pytest.fail('must not infer on version conflict')
    p.embedding_sha256='c'*64
    with pytest.raises(DomainError) as exc:risk_candidates(repo,p,RiskCandidateRequest(query='x',expected_search_fingerprint=first['search_fingerprint']))
    assert exc.value.status==409

def test_http_auth_capabilities_legacy_and_new_route(bundle):
    repo,_,_=bundle;p=provider(bundle)
    app=create_app(database=repo.db,api_key=KEY,search_provider=p)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        assert c.post('/api/v1/search/risk-candidates',json={'query':'가상'},headers={'X-Project-Key':'wrong'}).status_code==401
        assert c.get('/api/v1/capabilities').json()['risk_candidates']['enabled']
        r=c.post('/api/v1/search/risk-candidates',json={'query':'가상'})
        assert r.status_code==200 and r.headers['cache-control']=='no-store'
        assert len(r.json()['items'])==5
        legacy=c.get('/api/v1/search',params={'q':'가상','limit':9}).json()
        assert len(legacy['items'])==9 and 'supporting_documents' not in legacy['items'][0]
        assert c.post('/api/v1/search/risk-candidates',json={'query':' '}).status_code==422
        assert c.post('/api/v1/search/risk-candidates',json={'query':'x','top_k':30}).status_code==422

def test_missing_e5_configuration_never_falls_back(bundle,monkeypatch):
    monkeypatch.setenv('SEARCH_BACKEND','e5')
    for key in ('ANALYSIS_REPO_PATH','BM25_DATA_PATH','BM25_SOURCE_SHA256','E5_MODEL_PATH','E5_CACHE_PATH'):
        monkeypatch.delenv(key,raising=False)
    with pytest.raises(DomainError):search_from_env(bundle[0])
    with pytest.raises(DomainError):risk_candidates(bundle[0],None,RiskCandidateRequest(query='x'))

def test_missing_or_unreviewed_model_or_code(tmp_path):
    with pytest.raises(DomainError):verify_model(tmp_path)
    code=tmp_path/'changed.py';code.write_text("raise RuntimeError('must not execute')")
    with pytest.raises(DomainError) as exc:reviewed_module(code,GROUP_BLOB,'changed')
    assert exc.value.code=='SEARCH_CODE_REVIEW_REQUIRED'

def test_actual_pinned_analyst_grouping_parity(bundle,monkeypatch):
    root=os.environ.get('BACKEND_E5_ANALYSIS_TEST_ROOT')
    if not root:pytest.skip('Set read-only analyst checkout for exact grouping parity; not an E5 inference test')
    monkeypatch.setitem(sys.modules,'bm25_search',load_analysis_module(root))
    mod=reviewed_module(Path(root)/'src/retrieval/search_risk_candidates.py',GROUP_BLOB,'reviewed_groups_test')
    repo,_,_=bundle;p=provider(bundle,aggregate=mod.aggregate_candidates)
    result=risk_candidates(repo,p,RiskCandidateRequest(query='가상'))
    expected=mod.aggregate_candidates(p.search('가상',20),top_k=5)
    assert [x['representative_document_id'] for x in result['items']]==[x['representative_document_id'] for x in expected]
    for actual,group in zip(result['items'],expected):
        assert actual['group_source_ids']==group['source_ids']
        assert [x['document_id'] for x in actual['supporting_documents']]==[x['document_id'] for x in group['supporting_documents']]


def test_human_exclusion_refills_in_original_order_and_keeps_all_provenance(bundle):
    repo,_,_=bundle;p=provider(bundle)
    original=risk_candidates(repo,p,RiskCandidateRequest(query='가상'))
    excluded=original['items'][0]['candidate_id']
    changed=risk_candidates(repo,p,RiskCandidateRequest(query='가상',expected_search_fingerprint=original['search_fingerprint'],excluded_candidate_ids=[excluded]))
    assert len(changed['items'])==5 and excluded not in {i['candidate_id'] for i in changed['items']}
    assert [i['first_rank'] for i in changed['items']]==[4,5,6,7,8]
    assert changed['items'][0]['source_ids']==original['items'][1]['source_ids']
    assert changed['selection']['automatic_relevance_filter_applied'] is False
    assert changed['snapshot_id']!=original['snapshot_id']


def test_exclusions_need_matching_identity_and_current_pool(bundle):
    repo,_,_=bundle;p=provider(bundle)
    with pytest.raises(DomainError) as exc:
        risk_candidates(repo,p,RiskCandidateRequest(query='x',excluded_candidate_ids=['f'*64]))
    assert exc.value.code=='SEARCH_FINGERPRINT_REQUIRED'
    original=risk_candidates(repo,p,RiskCandidateRequest(query='x'))
    with pytest.raises(DomainError) as exc:
        risk_candidates(repo,p,RiskCandidateRequest(query='x',expected_search_fingerprint=original['search_fingerprint'],excluded_candidate_ids=['f'*64]))
    assert exc.value.code=='INVALID_CANDIDATE_EXCLUSION'


def test_excluding_entire_pool_never_invents_replacements(bundle):
    repo,_,_=bundle;p=provider(bundle)
    first=risk_candidates(repo,p,RiskCandidateRequest(query='x'))
    second=risk_candidates(repo,p,RiskCandidateRequest(query='x',expected_search_fingerprint=first['search_fingerprint'],excluded_candidate_ids=[i['candidate_id'] for i in first['items']]))
    ids=[i['candidate_id'] for i in first['items']+second['items']]
    final=risk_candidates(repo,p,RiskCandidateRequest(query='x',expected_search_fingerprint=first['search_fingerprint'],excluded_candidate_ids=ids))
    assert final['items']==[] and final['state']=='no_results'
    assert final['selection']['remaining_unique_risks_in_pool']==0
    assert 'FEWER_THAN_FIVE_CANDIDATES' in final['review_flags']


def test_missing_measures_remain_empty_and_are_flagged(bundle,monkeypatch):
    repo,_,_=bundle;p=provider(bundle)
    from app.risk_candidate_api import retrieve as real_retrieve
    import app.risk_candidate_api as module
    def missing(*args,**kw):
        result=real_retrieve(*args,**kw)
        result['items'][0]['metadata']['current_measure']=None
        return result
    monkeypatch.setattr(module,'retrieve',missing)
    result=risk_candidates(repo,p,RiskCandidateRequest(query='x'))
    assert result['items'][0]['metadata']['current_measure'] is None
    assert 'REPRESENTATIVE_CURRENT_MEASURE_MISSING' in result['items'][0]['review_flags']
    assert result['items'][0]['supporting_documents'][1]['metadata']['current_measure']=='문서 1 현재조치'


@pytest.mark.parametrize('ids',[['not-an-id'],['a'*64,'a'*64],['a'*64]*21])
def test_malformed_exclusions_are_rejected_before_search(ids):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):RiskCandidateRequest(query='x',excluded_candidate_ids=ids)
