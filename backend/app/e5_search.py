"""Issue #3 E5 Dense-B handoff; analyst ranking/grouping stay read-only."""
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import threading
from .analysis_search import AnalysisBM25Search, load_analysis_module, invalid
from .corpus_snapshot import read_corpus_snapshot
from .errors import DomainError

ANALYSIS_COMMIT='ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2'
DENSE_BLOB='afc68afbc95e08b7cda1a5bc1458fd53bba0c8c3'
GROUP_BLOB='93b75f845287e031687e822327ec0518f4125bf7'
MODEL_NAME='intfloat/multilingual-e5-small'
MODEL_REVISION='614241f622f53c4eeff9890bdc4f31cfecc418b3'
WEIGHTS_SHA256='1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477'
MODEL_FILES={'1_Pooling/config.json','config.json','model.safetensors','modules.json',
             'sentence_bert_config.json','sentencepiece.bpe.model','special_tokens_map.json',
             'tokenizer.json','tokenizer_config.json'}
IMPORT_LOCK=threading.Lock()

def reviewed_module(path,blob,name):
    if not path.is_file():raise DomainError('SEARCH_MODULE_MISSING','분석팀 E5 코드가 필요합니다.',503)
    data=path.read_bytes().replace(b'\r\n',b'\n')
    if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()!=blob:
        raise DomainError('SEARCH_CODE_REVIEW_REQUIRED','E5 검색·후처리 코드 버전을 확인하세요.',503)
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
    exec(compile(data,str(path),'exec'),module.__dict__)
    return module

def load_modules(root):
    root=Path(root).resolve()/'src/retrieval'
    with IMPORT_LOCK:
        previous={name:sys.modules.get(name) for name in ('bm25_search','dense_search')}
        try:
            sys.modules['bm25_search']=load_analysis_module(root.parents[1])
            dense=reviewed_module(root/'dense_search.py',DENSE_BLOB,'_reviewed_e5_dense')
            sys.modules['dense_search']=dense
            grouping=reviewed_module(root/'search_risk_candidates.py',GROUP_BLOB,'_reviewed_e5_groups')
            return dense,grouping
        except ImportError as exc:
            raise DomainError('SEARCH_DEPENDENCY_UNAVAILABLE','E5 실행 라이브러리를 불러올 수 없습니다. 서버 의존성과 운영체제 차단 기록을 확인하세요.',503) from exc
        finally:
            for name,old in previous.items():
                if old is None:sys.modules.pop(name,None)
                else:sys.modules[name]=old

def verify_model(root):
    root=Path(root).resolve()
    try:
        raw=(root/'backend-model-manifest.json').read_bytes();manifest=json.loads(raw)
        if (manifest['model']!=MODEL_NAME or manifest['revision']!=MODEL_REVISION
                or set(manifest['files'])!=MODEL_FILES or manifest['files']['model.safetensors']!=WEIGHTS_SHA256):
            raise ValueError('Manifest identity mismatch')
        for name,expected in manifest['files'].items():
            path=root/name
            if path.is_symlink() or not path.is_file():raise ValueError('Model file missing or symlink')
            with path.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
            if actual!=expected:raise ValueError('Model file hash mismatch')
        return hashlib.sha256(raw).hexdigest()
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DomainError('E5_MODEL_IDENTITY_INVALID','고정 E5 모델 파일·버전·해시를 확인하세요.',503) from exc

class AnalysisE5Search(AnalysisBM25Search):
    def __init__(self,repo,*,documents,source_sha256,retriever_factory,aggregate,
                 model_manifest_sha256,corpus_sha256):
        super().__init__(repo,documents=documents,source_sha256=source_sha256,
            retriever_factory=retriever_factory,mode='B',corpus_sha256=corpus_sha256)
        import numpy as np
        matrix=np.asarray(self.retriever.embeddings,dtype=np.float32)
        if (matrix.shape!=(len(documents),384) or not np.isfinite(matrix).all()
                or not np.allclose(np.linalg.norm(matrix,axis=1),1,atol=.005)):
            raise DomainError('E5_CACHE_INVALID','E5 임베딩 캐시의 크기·정규화를 확인하세요.',503)
        self.embedding_sha256=hashlib.sha256(matrix.astype('<f4').tobytes()).hexdigest()
        self.model_manifest_sha256=model_manifest_sha256;self.aggregate=aggregate
        self.lock=threading.Lock()

    @classmethod
    def from_paths(cls,repo,*,analysis_root,data_path,source_sha256,model_path,cache_dir):
        documents,corpus_hash=read_corpus_snapshot(data_path)
        manifest_hash=verify_model(model_path)
        dense,grouping=load_modules(analysis_root)
        # Cache namespace includes the immutable model/corpus identity, not just its directory.
        cache = Path(cache_dir).resolve() / MODEL_REVISION / corpus_hash
        # The analysis module appends its own filename to both immutable hashes.
        # Use Windows' extended-length syntax so NumPy can open that exact file.
        if os.name == 'nt':
            absolute = str(cache)
            if not absolute.startswith('\\\\?\\'):
                namespace = '\\\\?\\UNC\\' + absolute[2:] if absolute.startswith('\\\\') else '\\\\?\\' + absolute
                cache = Path(namespace)
        def factory(documents,mode):
            import torch
            torch.set_num_threads(8)
            return dense.DenseRetriever(documents,mode=mode,model_name=str(Path(model_path).resolve()),cache_dir=cache,batch_size=32)
        return cls(repo,documents=documents,source_sha256=source_sha256,retriever_factory=factory,
            aggregate=grouping.aggregate_candidates,model_manifest_sha256=manifest_hash,corpus_sha256=corpus_hash)

    def status(self):
        return {'engine':'e5','mode':'B','model_name':MODEL_NAME,'model_revision':MODEL_REVISION,
            'model_manifest_sha256':self.model_manifest_sha256,'embedding_sha256':self.embedding_sha256,
            'embedding_dimension':384,'document_count':len(self.document_map),'source_count':self.source_count,
            'corpus_sha256':self.corpus_sha256,'source_sha256':self.source_sha256,
            'analysis_commit':ANALYSIS_COMMIT,'retrieval_blob':DENSE_BLOB,'postprocessing_blob':GROUP_BLOB,
            'document_prefix':'passage: ','query_prefix':'query: ','raw_pool_k':20,'candidate_top_k':5,
            'first_model_selected':True,'quality_validated':False}

    def search(self,query,limit):
        if not isinstance(query,str) or not query.strip() or len(query)>10000:
            raise DomainError('EMPTY_QUERY','작업 내용을 입력하세요.',422)
        if type(limit) is not int or not 1<=limit<=20:raise DomainError('INVALID_LIMIT','조회 수를 확인하세요.',422)
        with self.lock:results=self.retriever.search(query=query,top_k=limit)
        if not isinstance(results,list) or len(results)>limit:raise invalid()
        output=[];seen=set()
        for hit in results:
            if not isinstance(hit,dict):raise invalid()
            doc_id,score=hit.get('document_id'),hit.get('score')
            if not isinstance(doc_id,str) or doc_id in seen or doc_id not in self.document_map:raise invalid()
            if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score) or not -1.00001<=score<=1.00001:raise invalid()
            original=self.document_map[doc_id]
            if hit.get('metadata')!=original['metadata'] or hit.get('source_ids')!=original['source_ids']:raise invalid()
            seen.add(doc_id);output.append({**copy.deepcopy(original),'score':float(score)})
        return output

def e5_from_env(repo):
    keys=('ANALYSIS_REPO_PATH','BM25_DATA_PATH','BM25_SOURCE_SHA256','E5_MODEL_PATH','E5_CACHE_PATH')
    if not all(os.environ.get(k) for k in keys):raise DomainError('SEARCH_CONFIG_INVALID','E5 코드·코퍼스·모델·캐시 설정이 필요합니다.',503)
    return AnalysisE5Search.from_paths(repo,analysis_root=os.environ[keys[0]],data_path=os.environ[keys[1]],
        source_sha256=os.environ[keys[2]],model_path=os.environ[keys[3]],cache_dir=os.environ[keys[4]])
