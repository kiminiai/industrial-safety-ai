"""Read-only runtime smoke checks. CLI requires MySQL; no silent test fallback."""
import argparse
import hashlib
import json
import time
from sqlalchemy.exc import SQLAlchemyError
from .analysis_search import AnalysisBM25Search, search_from_env
from .db import Database, database_url_from_env
from .errors import DomainError
from .repository import Repository


def verify_search(repo, provider, query, limit=5):
    if not isinstance(provider, AnalysisBM25Search):
        raise ValueError('BM25_CONNECTION_REQUIRED')
    before = repo.summary()
    start = time.perf_counter()
    hits = provider.search(query, limit)
    direct = provider.retriever.search(query=query, top_k=limit)
    actual = [(item['document_id'], item['score']) for item in hits]
    expected = [(item['document_id'], item['score']) for item in direct]
    if actual != expected:
        raise ValueError('RANKING_CHANGED_AT_BACKEND_BOUNDARY')
    for hit in hits:
        for source in hit['source_records']:
            evidence = repo.chunk(source['chunk_id'])
            catalog = repo.catalog_item(source['catalog_id'])
            if evidence['source_row'] != source['source_row'] or catalog['chunk_id'] != source['chunk_id']:
                raise ValueError('SEARCH_REFERENCE_MISMATCH')
    if before != repo.summary():
        raise ValueError('DATA_COUNTS_CHANGED_DURING_CHECK')
    return {
        'status': 'runtime_smoke_passed', 'storage': 'sqlite_offline_test' if repo.db.is_test else 'mysql',
        'query_sha256': hashlib.sha256(query.encode()).hexdigest(),
        'requested_k': limit, 'returned_count': len(hits),
        'state': 'results' if hits else 'no_results', 'ranking_preserved': True,
        'references_verified': True, 'database_counts_unchanged': True,
        'elapsed_ms': round((time.perf_counter() - start) * 1000, 3),
        'search': provider.status(), 'quality_evaluation': 'not_performed',
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Verify the configured MySQL/BM25 runtime without writes.')
    parser.add_argument('--query', required=True)
    parser.add_argument('--limit', default=5, type=int)
    args = parser.parse_args(argv)
    db = None
    try:
        db = Database(database_url_from_env())
        db.check_ready(deep=True)
        repo = Repository(db)
        report = verify_search(repo, search_from_env(repo), args.query, args.limit)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, RuntimeError, DomainError, SQLAlchemyError, ImportError, OSError):
        print(json.dumps({'status': 'runtime_smoke_failed', 'storage_expected': 'mysql', 'writes_requested': False}))
        return 2
    finally:
        if db is not None:
            db.close()


if __name__ == '__main__':
    raise SystemExit(main())
