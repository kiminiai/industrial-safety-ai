'''Explicit boundaries for analysis-owned retrieval and a later approved LLM.

No implicit embedding model, network call, external API or downloaded weights.
ChromaCollection can be a real local Chroma collection when installed by the team.
'''
import math
from typing import Protocol
from .errors import DomainError

class SearchProvider(Protocol):
    def search(self, query: str, limit: int) -> list[dict]: ...

class DraftProvider(Protocol):
    name: str
    async def generate(self, *, work_text: str, evidence: list[dict], schema: dict) -> dict | str: ...

class DisabledSearch:
    def search(self, query, limit):
        raise DomainError('SEARCH_NOT_CONFIGURED','분석 담당 검색 모듈이 연결되지 않았습니다. 등록목록 조회와 검색은 다릅니다.',503)

class DisabledDraft:
    name='not_configured'
    async def generate(self, **kwargs):
        raise DomainError('MODEL_NOT_CONFIGURED','승인된 LLM 실행 경로가 연결되지 않았습니다.',503)

class ExplicitVectorIndex:
    '''Backend-owned Chroma adapter accepting precomputed vectors from analysis.

    The target collection must already have a matching model/version/dimension
    metadata; never call Chroma's default embedding function.
    '''
    def __init__(self, collection, *, model_name: str, model_revision: str, dimension: int):
        if not model_name or not model_revision or not 1 <= dimension <= 65536:
            raise ValueError('An explicit embedding identity and dimension are required.')
        self.collection=collection; self.dimension=dimension
        self.identity={'model_name':model_name,'model_revision':model_revision,'dimension':dimension}
        if not collection.metadata or any(collection.metadata.get(k)!=v for k,v in self.identity.items()):
            raise DomainError('EMBEDDING_IDENTITY_MISMATCH','컬렉션 모델·버전·차원이 전달된 벡터와 다릅니다.',409)

    def _vector(self, values):
        if len(values)!=self.dimension or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in values):
            raise DomainError('INVALID_VECTOR','벡터 차원 또는 유한수 값이 잘못됐습니다.',422)
        if not any(x!=0 for x in values):
            raise DomainError('ZERO_VECTOR','영벡터를 검색 임베딩으로 사용할 수 없습니다.',422)

    def upsert(self, *, ids, documents, embeddings, metadatas):
        if not ids or len(ids)>512 or len(set(ids))!=len(ids): raise ValueError('Unique IDs and 1..512 records required.')
        if not (len(ids)==len(documents)==len(embeddings)==len(metadatas)): raise ValueError('Batch lengths differ.')
        for i,vector in enumerate(embeddings):
            self._vector(vector)
            if not isinstance(documents[i],str) or not documents[i].strip() or metadatas[i].get('chunk_id')!=ids[i]:
                raise ValueError('Each document must be linked by its identical chunk_id.')
        self.collection.upsert(ids=ids,documents=documents,embeddings=embeddings,metadatas=metadatas)

    def query(self, *, embedding, limit=5):
        self._vector(embedding)
        if not 1<=limit<=50: raise ValueError('limit must be 1..50')
        n=self.collection.count()
        if n==0: return {'ids':[[]],'distances':[[]],'documents':[[]],'metadatas':[[]]}
        return self.collection.query(query_embeddings=[embedding],n_results=min(n,limit),
                                     include=['distances','documents','metadatas'])
