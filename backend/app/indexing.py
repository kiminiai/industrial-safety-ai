"""Backend-only, precomputed-vector ingestion into a NEW Chroma collection.

No embeddings are trained/generated here; the analysis team owns them. Only a
ready, fully validated collection may be attached to the serving provider.
The caller creates a separate empty collection, never the current serving one.
"""
import hashlib
import math
from .errors import DomainError
from .integrations import ExplicitVectorIndex


def corpus_digest(records):
    digest=hashlib.sha256()
    for item in sorted(records,key=lambda x:x['chunk_id']):
        digest.update((item['chunk_id']+'\n'+item['text_sha256']+'\n').encode())
    return digest.hexdigest()


def build_staged_index(repository, collection, *, records, model_name, model_revision, dimension):
    """Fail before writes on bad inputs; failures during upsert leave BUILDING.

    records: [{chunk_id, text_sha256, embedding}]. Raw text is resolved from the
    authoritative DB, not trusted from a caller-supplied duplicate text field.
    """
    if not isinstance(records,list) or not 1<=len(records)<=100000:
        raise ValueError('Provide 1..100000 precomputed vector records.')
    if not isinstance(collection.metadata,dict) or collection.metadata.get('index_state')!='building':
        raise ValueError('Create a separate collection with index_state=building before indexing.')
    if collection.count()!=0:
        raise ValueError('Refusing to overwrite a nonempty collection. Build a new version instead.')
    adapter=ExplicitVectorIndex(collection,model_name=model_name,model_revision=model_revision,dimension=dimension)
    seen=set()
    for item in records:
        if not isinstance(item,dict) or set(item)!={'chunk_id','text_sha256','embedding'}:
            raise ValueError('Vector records require exactly chunk_id, text_sha256 and embedding.')
        cid=item['chunk_id']
        if not isinstance(cid,str) or not 1<=len(cid)<=120 or cid in seen:
            raise ValueError('Chunk IDs must be nonempty, bounded and unique.')
        if not isinstance(item['embedding'],list):raise ValueError('Embeddings must be numeric lists.')
        adapter._vector(item['embedding'])
        seen.add(cid)
    # Resolve all evidence and validate hash before the first external-store write.
    evidence=[]
    for start in range(0,len(records),256):
        batch=records[start:start+256]
        resolved=repository.chunks([r['chunk_id'] for r in batch])
        for record,source in zip(batch,resolved):
            if record['text_sha256']!=hashlib.sha256(source['text'].encode()).hexdigest():
                raise ValueError('Vector source hash differs from the stored source text; rebuild embeddings.')
            evidence.append(source)
    for start in range(0,len(records),100):
        batch=records[start:start+100]; sources=evidence[start:start+100]
        adapter.upsert(ids=[r['chunk_id'] for r in batch],documents=[r['text'] for r in sources],
            embeddings=[r['embedding'] for r in batch],metadatas=[{
                'chunk_id':r['chunk_id'],'document_id':r['document_id'],
                'source_row':r['source_row'],'text_sha256':x['text_sha256']
            } for x,r in zip(batch,sources)])
    if collection.count()!=len(records):
        raise DomainError('INDEX_BUILD_INCOMPLETE','벡터 적재 건수가 원본 목록과 일치하지 않습니다.',500)
    digest=corpus_digest(records)
    # Chroma modify replaces metadata: retain the explicit model/version identity.
    collection.modify(metadata={**collection.metadata, 'index_state':'ready',
        'record_count':len(records),'corpus_digest':digest})
    return {'state':'ready','records':len(records),'corpus_digest':digest,
            'embedding_generated_by_backend':False,'serving_switched':False}
