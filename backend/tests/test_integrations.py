from app.db import Database
import asyncio
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.ingest import ingest
from app.integrations import ExplicitVectorIndex
from app.errors import DomainError
from conftest import KEY

class FakeCollection:
    metadata={'model_name':'synthetic-model','model_revision':'test-v1','dimension':2}
    n=0
    def upsert(self,**kw): self.saved=kw; self.n=len(kw['ids'])
    def count(self): return self.n
    def query(self,**kw): self.queried=kw; return {'ids':[['synthetic-chunk']]}


def test_chroma_adapter_explicit_vectors_only():
    c=FakeCollection(); v=ExplicitVectorIndex(c,model_name='synthetic-model',model_revision='test-v1',dimension=2)
    assert v.query(embedding=[1,2])['ids']==[[]]
    v.upsert(ids=['a'],documents=['synthetic'],embeddings=[[1,2]],metadatas=[{'chunk_id':'a'}])
    v.query(embedding=[2,3],limit=5)
    assert c.queried['n_results']==1 and 'query_texts' not in c.queried
    assert c.saved['embeddings']==[[1,2]]

@pytest.mark.parametrize('vector',[[1],[0,0],[1,float('nan')],[1,float('inf')],[True,1]])
def test_bad_vectors_rejected(vector):
    v=ExplicitVectorIndex(FakeCollection(),model_name='synthetic-model',model_revision='test-v1',dimension=2)
    with pytest.raises(DomainError): v.query(embedding=vector)


def test_wrong_embedding_identity():
    with pytest.raises(DomainError): ExplicitVectorIndex(FakeCollection(),model_name='other',model_revision='test-v1',dimension=2)

class FakeLocalModel:
    name='synthetic-test-provider'; local_only=True
    def __init__(self,mode='ok'): self.mode=mode
    async def generate(self,**kw):
        if self.mode=='timeout': await asyncio.sleep(1)
        if self.mode=='failure': raise RuntimeError('SECRET_PROVIDER_MESSAGE')
        if self.mode=='invalid': return {'unexpected':'bad'}
        cid=kw['evidence'][0]['chunk_id'] if self.mode!='citation' else 'made_up_id'
        result={'candidates':[{'hazard':'가상 후보','proposed_reduction_measures':['가상 대책'],'citation_chunk_ids':[cid]}]}
        if self.mode=='unsafe_field': result['candidates'][0]['risk_grade']='하'
        return result

class FakeSearch:
    def __init__(self,ids): self.ids=ids
    def search(self,query,limit): return [{'chunk_id':x} for x in self.ids]

@pytest.mark.parametrize('mode,expected',[
    ('ok',200),('invalid',502),('citation',502),('unsafe_field',502),('failure',502),('timeout',504)])
def test_generation_boundaries(tmp_path,source_bundle,mode,expected):
    app=create_app(database=Database.for_test(tmp_path/'local.db'),api_key=KEY,draft_provider=FakeLocalModel(mode),model_timeout_seconds=.01)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        ingest(app.state.repository.db,source_bundle)
        chunk=c.get('/api/v1/hazards').json()['items'][0]['chunk_id']
        response=c.post('/api/v1/drafts',json={'work_text':'가상 작업','chunk_ids':[chunk]})
        assert response.status_code==expected,response.text
        assert 'SECRET_PROVIDER_MESSAGE' not in response.text
        with app.state.repository.db.session() as db:
            run=db.execute('SELECT * FROM ai_runs').fetchone()
            assert run['status']==('succeeded' if mode=='ok' else 'failed')
            cited=db.execute('SELECT used_in_output FROM retrieval_evidence').fetchone()[0]
            assert cited==(1 if mode=='ok' else 0)
        if mode=='ok':
            assert response.json()['status']=='draft' and response.json()['data']['candidates'][0]['citation_chunk_ids']==[chunk]

def test_external_data_egress_blocked(tmp_path,source_bundle):
    provider=FakeLocalModel(); provider.local_only=False
    app=create_app(database=Database.for_test(tmp_path/'private.db'),api_key=KEY,draft_provider=provider)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        ingest(app.state.repository.db,source_bundle)
        cid=c.get('/api/v1/hazards').json()['items'][0]['chunk_id']
        r=c.post('/api/v1/drafts',json={'work_text':'작업','chunk_ids':[cid]})
        assert r.status_code==403 and r.json()['error']['code']=='DATA_EGRESS_NOT_APPROVED'

def test_missing_evidence_blocks_model(tmp_path,source_bundle):
    app=create_app(database=Database.for_test(tmp_path/'local.db'),api_key=KEY,draft_provider=FakeLocalModel())
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        assert c.post('/api/v1/drafts',json={'work_text':'작업','chunk_ids':[]}).status_code==422
        assert c.post('/api/v1/drafts',json={'work_text':'작업','chunk_ids':['missing']}).status_code==404

def test_search_empty_stale_and_duplicates(tmp_path,source_bundle):
    search=FakeSearch([])
    app=create_app(database=Database.for_test(tmp_path/'local.db'),api_key=KEY,search_provider=search)
    with TestClient(app,headers={'X-Project-Key':KEY}) as c:
        ingest(app.state.repository.db,source_bundle)
        assert c.get('/api/v1/search?q=가상').json()['state']=='no_results'
        cid=c.get('/api/v1/hazards').json()['items'][0]['chunk_id']; search.ids=[cid,cid]
        assert len(c.get('/api/v1/search?q=가상').json()['items'])==1
        search.ids=['missing']; assert c.get('/api/v1/search?q=가상').status_code==502
