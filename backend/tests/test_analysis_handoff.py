"""Synthetic backend contract tests; no corporate source content in Git."""
import copy
import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from app.analysis_search import AnalysisBM25Search, FIELDS, normalized, search_from_env, load_analysis_module
from app.db import Database
from app.errors import DomainError
from app.ingest import HEADERS, ingest
from app.main import create_app
from app.repository import Repository
from conftest import KEY


class FixtureRetriever:
    builds = 0
    def __init__(self, documents, mode='A'):
        FixtureRetriever.builds += 1
        self.documents, self.mode = documents, mode
    def search(self, query, top_k=5):
        if query == '검색결과없음': return []
        return [{k:d[k] for k in ('document_id','metadata','source_ids')} | {'score':1.5}
                for d in self.documents[:top_k]]


@pytest.fixture
def handoff(tmp_path):
    rows=[dict(zip(HEADERS,['TEST-1','가상 운반','가상 충돌','충돌',None,'가상 대책','미평가',None])),
          dict(zip(HEADERS,['TEST-2','가상 운반','가상 충돌','충돌',None,'가상 대책','미평가',None])),
          dict(zip(HEADERS,['TEST-3','가상 점검','가상 낙하','낙하','가상 조치',None,'하','가상 산정']))]
    sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
    db=Database.for_test(tmp_path/'db.sqlite3'); db.initialize()
    ingest(db,{'source_name':'synthetic.xlsx','sheet_name':'synthetic','sha256':sha,'headers':HEADERS,'records':rows})
    docs=[]
    for i,indexes in enumerate(([0,1],[2]),1):
        raw=rows[indexes[0]]; meta={en:normalized(raw[kr]) for en,kr in FIELDS.items()}
        meta['source_type']='company_risk_assessment'
        refs=[{'source_id':rows[j]['관리번호'],'source_row':j+2} for j in indexes]
        docs.append({'document_id':f'DOC-{i:05d}','metadata':meta,
            'search_text_work':f"작업 단계: {meta['work_step']}",
            'search_text_work_risk':f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}",
            'source_records':refs,'source_ids':[r['source_id'] for r in refs],'source_count':len(refs)})
    yield Repository(db),docs,sha
    db.close()


def make(handoff,**kwargs):
    repo,docs,sha=handoff
    return AnalysisBM25Search(repo,documents=docs,source_sha256=sha,retriever_factory=FixtureRetriever,**kwargs)


@pytest.mark.parametrize('mode',['A','B'])
def test_grouped_sources(handoff,mode):
    provider=make(handoff,mode=mode); result=provider.search('가상',1)
    assert len(result)==1 and result[0]['source_count']==2
    assert len(result[0]['source_records'])==2
    assert result[0]['chunk_id']==result[0]['source_records'][0]['chunk_id']
    assert result[0]['metadata']['risk_level']=='미평가'
    assert result[0]['metadata']['current_measure'] is None
    assert provider.status()['source_count']==3
    assert provider.status()['quality_validated'] is False
    assert provider.retriever.mode==mode


def test_no_results_and_single_build(handoff):
    start=FixtureRetriever.builds; provider=make(handoff)
    assert provider.search('검색결과없음',5)==[]
    for _ in range(5): provider.search('가상',2)
    assert FixtureRetriever.builds==start+1


def test_output_is_copy(handoff):
    provider=make(handoff); result=provider.search('가상',1)
    result[0]['source_ids'].clear(); result[0]['metadata']['risk_factor']='tampered'
    assert provider.search('가상',1)[0]['metadata']['risk_factor']=='가상 충돌'


@pytest.mark.parametrize('mutation',[
    'missing_source','wrong_row','wrong_id','wrong_content','wrong_count','wrong_ids',
    'duplicate_doc','duplicate_source','wrong_text','wrong_type','partial','sha',
    'bool_row','bool_count','empty_work','missing_meta','duplicate_content'])
def test_reject_corrupt_corpus(handoff,mutation):
    repo,docs,sha=handoff; docs=copy.deepcopy(docs)
    if mutation=='missing_source': docs[0]['source_records'][0]['source_row']=999
    elif mutation=='wrong_row': docs[0]['source_records'][0]['source_row']=4
    elif mutation=='wrong_id': docs[0]['source_records'][0]['source_id']='OTHER'
    elif mutation=='wrong_content': docs[0]['metadata']['current_measure']='invented'
    elif mutation=='wrong_count': docs[0]['source_count']=1
    elif mutation=='wrong_ids': docs[0]['source_ids']=['OTHER']
    elif mutation=='duplicate_doc': docs[1]['document_id']=docs[0]['document_id']
    elif mutation=='duplicate_source':
        docs[1]['source_records']=copy.deepcopy(docs[0]['source_records']); docs[1]['source_count']=2; docs[1]['source_ids']=list(docs[0]['source_ids'])
    elif mutation=='wrong_text': docs[0]['search_text_work']='tampered'
    elif mutation=='wrong_type': docs[0]['metadata']['risk_factor']=23
    elif mutation=='partial': docs=docs[:1]
    elif mutation=='sha': sha='0'*64
    elif mutation=='bool_row': docs[0]['source_records'][0]['source_row']=True
    elif mutation=='bool_count': docs[0]['source_count']=True
    elif mutation=='empty_work': docs[0]['metadata']['work_step']=''
    elif mutation=='missing_meta': del docs[0]['metadata']['current_measure']
    elif mutation=='duplicate_content': docs[1]=copy.deepcopy(docs[0]); docs[1]['document_id']='DOC-99999'
    with pytest.raises(DomainError): make((repo,docs,sha))


@pytest.mark.parametrize('score',[float('nan'),float('inf'),-1,0,True,'1'])
def test_bad_scores(handoff,score):
    provider=make(handoff); valid=provider.retriever.search('x',1)[0]
    provider.retriever.search=lambda **kw:[valid|{'score':score}]
    with pytest.raises(DomainError): provider.search('x',1)


@pytest.mark.parametrize('q,k',[('',5),('  ',5),('x',0),('x',21),('x',True),('x'*10001,1)])
def test_bounds(handoff,q,k):
    with pytest.raises(DomainError): make(handoff).search(q,k)


def test_api_evidence_and_selection(handoff):
    repo,_,_=handoff; provider=make(handoff)
    app=create_app(database=repo.db,api_key=KEY,search_provider=provider)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        response=c.get('/api/v1/search',params={'q':'가상','limit':1})
        assert response.status_code==200
        item=response.json()['items'][0]
        assert item['evidence']['chunk_id']==item['citation_chunk_id']
        assert item['source_count']==2
        assert c.get('/api/v1/sources/chunks/'+item['citation_chunk_id']).status_code==200
        assert c.get('/api/v1/hazards/'+item['catalog_id']).status_code==200
        assert c.get('/api/v1/capabilities').json()['search']['mode']=='B'
        assert c.post('/api/v1/drafts',json={'work_text':'가상','chunk_ids':[item['citation_chunk_id']]}).status_code==503
        assert c.get('/api/v1/search',params={'q':'검색결과없음'}).json()['state']=='no_results'
        assert c.get('/api/v1/search',params={'q':'   '}).status_code==422
        assert c.get('/api/v1/search',params={'q':'가상'},headers={'X-Project-Key':'wrong'}).status_code==401


@pytest.mark.parametrize('engine',['invalid','bm25'])
def test_no_silent_fallback(handoff,monkeypatch,engine):
    monkeypatch.setenv('SEARCH_BACKEND',engine)
    for k in ['ANALYSIS_REPO_PATH','BM25_DATA_PATH','BM25_SOURCE_SHA256']: monkeypatch.delenv(k,raising=False)
    with pytest.raises(DomainError): search_from_env(handoff[0])


def test_changed_code_does_not_execute(tmp_path):
    with pytest.raises(DomainError): load_analysis_module(tmp_path)
    p=tmp_path/'src/retrieval/bm25_search.py'; p.parent.mkdir(parents=True)
    p.write_text("raise RuntimeError('must not execute')")
    with pytest.raises(DomainError) as exc: load_analysis_module(tmp_path)
    assert exc.value.code=='SEARCH_CODE_REVIEW_REQUIRED'


def test_startup_once(handoff,monkeypatch):
    import app.main as main
    provider=make(handoff); calls=[]
    def factory(repo): calls.append(repo); return provider
    monkeypatch.setattr(main,'search_from_env',factory)
    app=create_app(database=handoff[0].db,api_key=KEY)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        for _ in range(3): assert c.get('/api/v1/search',params={'q':'가상'}).status_code==200
    assert len(calls)==1
