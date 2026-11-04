import copy
import hashlib
import pytest
from app.indexing import build_staged_index
from app.providers import ChromaSearchProvider
from app.integrations import ExplicitVectorIndex

IDENTITY={'model_name':'synthetic-encoder','model_revision':'fixture-only','dimension':2}

class NewCollection:
    def __init__(self):self.metadata=dict(IDENTITY,index_state='building');self.rows={};self.calls=0
    def count(self):return len(self.rows)
    def upsert(self,*,ids,documents,embeddings,metadatas):
        self.calls+=1
        for i,cid in enumerate(ids):self.rows[cid]=(documents[i],embeddings[i],metadatas[i])
    def modify(self,*,metadata):self.metadata=metadata
    def query(self,**kwargs):return {'ids':[list(self.rows)[:kwargs['n_results']]]}

@pytest.fixture
def ready_inputs(client):
    repo=client.app.state.repository
    items=repo.catalog()['items']
    evidence=repo.chunks([x['chunk_id'] for x in items])
    vectors=[{'chunk_id':x['chunk_id'],'text_sha256':hashlib.sha256(x['text'].encode()).hexdigest(),
              'embedding':[1.,0.]} for x in evidence]
    return repo,vectors


def test_staged_build_no_model_download(ready_inputs):
    repo,vectors=ready_inputs;coll=NewCollection()
    result=build_staged_index(repo,coll,records=vectors,**IDENTITY)
    assert result['records']==2 and not result['serving_switched']
    assert coll.metadata['index_state']=='ready'
    provider=ChromaSearchProvider(ExplicitVectorIndex(coll,**IDENTITY),lambda q:[1.,0.],**IDENTITY)
    assert len(provider.search('합성 검색',5))==2
    assert all(row[2]['text_sha256'] for row in coll.rows.values())

@pytest.mark.parametrize('kind',['bad_hash','unknown_id','duplicates','wrong_dimension','not_finite','wrong_fields'])
def test_bad_vectors_rejected_before_first_write(ready_inputs,kind):
    repo,vectors=ready_inputs;coll=NewCollection();vectors=copy.deepcopy(vectors)
    if kind=='bad_hash':vectors[-1]['text_sha256']='x'*64
    elif kind=='unknown_id':vectors[-1]['chunk_id']='missing'
    elif kind=='duplicates':vectors.append(vectors[0])
    elif kind=='wrong_dimension':vectors[-1]['embedding']=[1.]
    elif kind=='not_finite':vectors[-1]['embedding']=[1.,float('nan')]
    else:vectors[-1]['text']='not trusted'
    from app.errors import DomainError
    with pytest.raises((ValueError,DomainError)):build_staged_index(repo,coll,records=vectors,**IDENTITY)
    assert coll.calls==0 and coll.count()==0 and coll.metadata['index_state']=='building'


def test_partial_index_is_never_ready(ready_inputs):
    repo,vectors=ready_inputs;coll=NewCollection()
    def fail(**kwargs):raise RuntimeError('storage failure')
    coll.upsert=fail
    with pytest.raises(RuntimeError):build_staged_index(repo,coll,records=vectors,**IDENTITY)
    with pytest.raises(ValueError,match='cannot be used'):
        ChromaSearchProvider(ExplicitVectorIndex(coll,**IDENTITY),lambda q:[1.,0.],**IDENTITY)
    assert coll.metadata['index_state']=='building'


def test_live_collection_is_not_overwritten(ready_inputs):
    repo,vectors=ready_inputs;coll=NewCollection()
    build_staged_index(repo,coll,records=vectors,**IDENTITY)
    with pytest.raises(ValueError):build_staged_index(repo,coll,records=vectors,**IDENTITY)
    assert coll.count()==2
