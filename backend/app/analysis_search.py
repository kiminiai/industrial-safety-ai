"""Read-only bridge to the analysis team's reviewed BM25 module (issue #3)."""
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path
from sqlalchemy import select
from . import tables as t
from .errors import DomainError
from .integrations import DisabledSearch

ANALYSIS_COMMIT = '8b5b9ce67d82ba92492ae4c121da57169fdd0233'
RETRIEVAL_BLOB = '69639d688423eadb6d2867bd7282fbc208fb1b6e'
FIELDS = {'work_step':'작업 단계', 'risk_factor':'유해·위험요인',
          'accident_type':'사고 유형', 'current_measure':'현재 안전조치',
          'additional_measure':'추가 위험감소 대책', 'risk_level':'위험등급',
          'risk_assessment_detail':'위험성 산정내역'}


def normalized(value):
    return None if value is None else str(value).strip() or None


def invalid():
    return DomainError('SEARCH_CORPUS_MISMATCH', '검색 자료와 원본 DB의 연결·내용·버전을 확인하세요.', 503)


def load_analysis_module(root):
    path = Path(root).resolve() / 'src/retrieval/bm25_search.py'
    if not path.is_file():
        raise DomainError('SEARCH_MODULE_MISSING', '분석팀 검색 코드 경로를 설정하세요.', 503)
    data = path.read_bytes().replace(b'\r\n', b'\n')
    blob = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    if blob != RETRIEVAL_BLOB:
        raise DomainError('SEARCH_CODE_REVIEW_REQUIRED', '검색 코드 버전 변경 후 규격 대조가 필요합니다.', 503)
    spec = importlib.util.spec_from_file_location('_reviewed_team_bm25', path)
    module = importlib.util.module_from_spec(spec)
    try:
        exec(compile(data, str(path), 'exec'), module.__dict__)
    except ImportError as exc:
        raise DomainError('SEARCH_DEPENDENCY_MISSING', '검색 의존성을 설치하세요.', 503) from exc
    return module


class AnalysisBM25Search:
    """One result is one grouped document, preserving ALL original source links."""
    def __init__(self, repo, *, documents, source_sha256, retriever_factory,
                 mode='B', corpus_sha256='injected-test-corpus'):
        if mode not in ('A','B') or not isinstance(source_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',source_sha256):
            raise invalid()
        if not isinstance(documents,list) or not 1 <= len(documents) <= 50000:
            raise invalid()
        self.mode = mode
        self.corpus_sha256 = corpus_sha256
        self.source_sha256 = source_sha256
        self.document_map = {}
        with repo.db.session() as c:
            source = c.execute(select(t.source_documents).where(t.source_documents.c.sha256 == source_sha256)).fetchone()
            if source is None: raise invalid()
            query = select(t.source_records,t.document_chunks.c.chunk_id,t.hazard_catalog.c.catalog_id).select_from(
                t.source_records.join(t.document_chunks,t.source_records.c.record_id == t.document_chunks.c.record_id)
                .join(t.hazard_catalog,t.document_chunks.c.chunk_id == t.hazard_catalog.c.chunk_id)).where(
                    t.source_records.c.document_id == source['document_id'])
            rows = [dict(r) for r in c.execute(query)]
        if len(rows) != source['record_count']: raise invalid()
        indexed = {r['source_row']:r for r in rows}
        if len(indexed) != len(rows): raise invalid()
        consumed, content_keys = set(), set()
        try:
            for doc in documents:
                doc_id, meta = doc['document_id'], doc['metadata']
                if not isinstance(doc_id,str) or not re.fullmatch(r'DOC-[0-9]{5,}',doc_id) or doc_id in self.document_map: raise invalid()
                if not isinstance(meta,dict) or set(meta) != set(FIELDS)|{'source_type'} or meta['source_type'] != 'company_risk_assessment': raise invalid()
                if any(v is not None and not isinstance(v,str) for v in meta.values()): raise invalid()
                if not meta['work_step'] or not meta['risk_factor']: raise invalid()
                content_key = tuple(meta[k] for k in FIELDS)
                if content_key in content_keys: raise invalid()
                content_keys.add(content_key)
                if doc['search_text_work'] != f"작업 단계: {meta['work_step']}": raise invalid()
                if doc['search_text_work_risk'] != f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}": raise invalid()
                refs = doc['source_records']
                if not isinstance(refs,list) or not refs or type(doc['source_count']) is not int or doc['source_count'] != len(refs): raise invalid()
                if doc['source_ids'] != [r['source_id'] for r in refs]: raise invalid()
                mapped = []
                for ref in refs:
                    rowno = ref['source_row']
                    if type(rowno) is not int or rowno in consumed or rowno not in indexed: raise invalid()
                    stored = indexed[rowno]
                    raw = json.loads(stored['raw_json'])
                    if hashlib.sha256(stored['raw_json'].encode()).hexdigest() != stored['content_sha256']: raise invalid()
                    if normalized(raw['관리번호']) != ref['source_id'] or normalized(stored['management_id']) != ref['source_id']: raise invalid()
                    if any(normalized(raw[kr]) != meta[en] for en,kr in FIELDS.items()): raise invalid()
                    consumed.add(rowno)
                    mapped.append({'source_id':ref['source_id'],'source_row':rowno,
                        'record_id':stored['record_id'],'chunk_id':stored['chunk_id'],'catalog_id':stored['catalog_id']})
                self.document_map[doc_id] = {'document_id':doc_id,'document_uid':f'{corpus_sha256}:{doc_id}',
                    'metadata':copy.deepcopy(meta),'source_ids':list(doc['source_ids']),
                    'source_records':mapped,'source_count':len(mapped),
                    'chunk_id':mapped[0]['chunk_id'],'catalog_id':mapped[0]['catalog_id']}
        except (KeyError,TypeError,ValueError) as exc:
            raise invalid() from exc
        if consumed != set(indexed): raise invalid()
        self.source_count = len(consumed)
        self.retriever = retriever_factory(documents,mode=mode)

    @classmethod
    def from_paths(cls,repo,*,analysis_root,data_path,source_sha256,mode='B'):
        module = load_analysis_module(analysis_root)
        path = Path(data_path).resolve()
        if not path.is_file() or path.stat().st_size > 64*1024*1024: raise invalid()
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        try: documents = module.load_documents(path)
        except (ValueError,UnicodeError) as exc: raise invalid() from exc
        if before != hashlib.sha256(path.read_bytes()).hexdigest(): raise invalid()
        return cls(repo,documents=documents,source_sha256=source_sha256,
            retriever_factory=module.BM25Retriever,mode=mode,corpus_sha256=before)

    def status(self):
        return {'engine':'bm25','mode':self.mode,'document_count':len(self.document_map),
            'source_count':self.source_count,'corpus_sha256':self.corpus_sha256,
            'source_sha256':self.source_sha256,'analysis_commit':ANALYSIS_COMMIT,
            'retrieval_blob':RETRIEVAL_BLOB,'quality_validated':False}

    def search(self,query,limit):
        if not isinstance(query,str) or not query.strip() or len(query)>10000:
            raise DomainError('EMPTY_QUERY','작업 내용을 입력하세요.',422)
        if type(limit) is not int or not 1<=limit<=20:
            raise DomainError('INVALID_LIMIT','검색 문서 수는 1~20개입니다.',422)
        results = self.retriever.search(query=query,top_k=limit)
        if not isinstance(results,list) or len(results)>limit: raise invalid()
        output,seen = [],set()
        for hit in results:
            if not isinstance(hit,dict): raise invalid()
            doc_id,score = hit.get('document_id'),hit.get('score')
            if not isinstance(doc_id,str) or doc_id in seen or doc_id not in self.document_map: raise invalid()
            if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score) or score<=0: raise invalid()
            original = self.document_map[doc_id]
            if hit.get('metadata') != original['metadata'] or hit.get('source_ids') != original['source_ids']: raise invalid()
            seen.add(doc_id)
            output.append({**copy.deepcopy(original),'score':float(score)})
        return output


def search_from_env(repo):
    engine = os.environ.get('SEARCH_BACKEND','disabled')
    if engine == 'disabled': return DisabledSearch()
    if engine != 'bm25':
        raise DomainError('SEARCH_CONFIG_INVALID','검색 설정은 disabled 또는 bm25입니다.',503)
    required = ['ANALYSIS_REPO_PATH','BM25_DATA_PATH','BM25_SOURCE_SHA256']
    if not all(os.environ.get(k) for k in required):
        raise DomainError('SEARCH_CONFIG_INVALID','분석 코드·자료·원본 해시 설정이 필요합니다.',503)
    return AnalysisBM25Search.from_paths(repo,analysis_root=os.environ['ANALYSIS_REPO_PATH'],
        data_path=os.environ['BM25_DATA_PATH'],source_sha256=os.environ['BM25_SOURCE_SHA256'],
        mode=os.environ.get('BM25_MODE','B'))
