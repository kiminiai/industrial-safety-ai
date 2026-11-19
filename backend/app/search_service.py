from .private_tracing import trace_stage
"""Shared GET/POST search response builder. The analyst owns ranking."""
from .analysis_search import AnalysisBM25Search
from .errors import DomainError


@trace_stage("retrieval.search")
def retrieve(repo, search, query: str, limit: int) -> dict:
    if not isinstance(query, str) or not query.strip() or len(query) > 10000:
        raise DomainError('EMPTY_QUERY', '작업 내용을 입력하세요.', 422)
    if type(limit) is not int or not 1 <= limit <= 20:
        raise DomainError('INVALID_LIMIT', '검색 문서 수는 1~20개입니다.', 422)
    try:
        hits = search.search(query, limit)
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError('SEARCH_FAILED', '검색 처리에 실패했습니다.', 502) from exc
    if not isinstance(hits, list) or len(hits) > limit:
        raise DomainError('INVALID_SEARCH_OUTPUT', '검색 결과 형식이 잘못됐습니다.', 502)
    unique, seen = [], set()
    for hit in hits:
        if not isinstance(hit, dict) or not isinstance(hit.get('chunk_id'), str) or not hit['chunk_id']:
            raise DomainError('INVALID_SEARCH_OUTPUT', '검색 결과의 근거 ID가 필요합니다.', 502)
        if hit['chunk_id'] not in seen:
            unique.append(hit)
            seen.add(hit['chunk_id'])
    try:
        # One bounded DB read instead of up to twenty identical-shaped reads.
        evidence = {item['chunk_id']: item for item in repo.chunks([h['chunk_id'] for h in unique])}
    except DomainError as exc:
        raise DomainError('INVALID_SEARCH_REFERENCE', '검색 인덱스와 원문 저장소가 일치하지 않습니다.', 502) from exc
    items = []
    for hit in unique:
        item = {'rank': len(items) + 1, 'evidence': evidence[hit['chunk_id']]}
        if isinstance(search, AnalysisBM25Search):
            item.update({key: hit[key] for key in (
                'document_id', 'document_uid', 'score', 'metadata',
                'source_ids', 'source_records', 'source_count', 'catalog_id')})
            item['citation_chunk_id'] = hit['chunk_id']
        items.append(item)
    return {'items': items, 'state': 'results' if items else 'no_results',
            'search': search.status() if isinstance(search, AnalysisBM25Search) else None,
            'notice': '검색 순위는 안전성 판단이 아닙니다. 근거와 현장 조건을 확인하세요.'}
