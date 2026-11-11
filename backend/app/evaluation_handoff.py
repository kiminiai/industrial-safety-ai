"""Read-only evaluation handoff checks, NOT a labeler or metric implementation.

An empty relevance stays unknown. This does not filter serving results, select
A/B, calculate performance, or decide whether an abstract risk should be zero.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from .corpus_snapshot import read_corpus_snapshot
from .errors import DomainError

QUERY_COLUMNS = ('query_id', 'query')
JUDGMENT_COLUMNS = ('query_id', 'query', 'document_id', 'work_step', 'risk_factor',
                    'accident_type', 'current_measure', 'relevance', 'notes')
MAX_CSV_BYTES = 8 * 1024 * 1024
MAX_ROWS = 50000


def read_csv_snapshot(path, required_columns):
    """Never write the analyst's queries or human labels back to disk."""
    try:
        with Path(path).open('rb') as stream:
            payload = stream.read(MAX_CSV_BYTES + 1)
        if len(payload) > MAX_CSV_BYTES:
            raise ValueError('CSV_TOO_LARGE')
        reader = csv.DictReader(io.StringIO(payload.decode('utf-8-sig'), newline=''), strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not set(required_columns) <= set(headers):
            raise ValueError('CSV_HEADERS_INVALID')
        rows = []
        for row in reader:
            if None in row or any(row.get(key) is None for key in headers):
                raise ValueError('CSV_ROW_INVALID')
            if len(rows) >= MAX_ROWS:
                raise ValueError('CSV_TOO_MANY_ROWS')
            rows.append(row)
        if not rows:
            raise ValueError('CSV_EMPTY')
        return rows, hashlib.sha256(payload).hexdigest()
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ValueError('CSV_READ_FAILED') from exc


def inspect_labels(queries, judgments, documents):
    """Validate pair identity and provenance without guessing missing labels.

    'complete' refers only to provided candidate labels, not exhaustive corpus
    judgments, field usability, relevance correctness, or model quality.
    """
    if not queries or not judgments or not documents:
        raise ValueError('EMPTY_HANDOFF')
    lookup = {}
    for doc in documents:
        key = doc.get('document_id') if isinstance(doc, dict) else None
        meta = doc.get('metadata') if isinstance(doc, dict) else None
        if not isinstance(key, str) or not key or key in lookup or not isinstance(meta, dict):
            raise ValueError('CORPUS_DOCUMENT_INVALID')
        if not all(k in meta for k in ('work_step', 'risk_factor', 'accident_type', 'current_measure')):
            raise ValueError('CORPUS_METADATA_INVALID')
        lookup[key] = meta
    query_lookup, summary = {}, {}
    for row in queries:
        qid, text = row.get('query_id'), row.get('query')
        if not isinstance(qid, str) or not qid.strip() or qid != qid.strip() or qid in query_lookup:
            raise ValueError('QUERY_ID_INVALID')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('QUERY_TEXT_INVALID')
        query_lookup[qid] = text.strip()
        summary[qid] = dict(candidate_count=0, labeled_count=0, pending_review_count=0, unjudged_count=0)
    labels = {'0': 0, '1': 0, '2': 0}
    seen = set()
    for row in judgments:
        if not set(JUDGMENT_COLUMNS) <= set(row) or any(not isinstance(row[k], str) for k in JUDGMENT_COLUMNS):
            raise ValueError('JUDGMENT_ROW_INVALID')
        qid, did = row['query_id'], row['document_id']
        if qid not in query_lookup or row['query'] != query_lookup[qid]:
            raise ValueError('JUDGMENT_QUERY_MISMATCH')
        if did not in lookup:
            raise ValueError('JUDGMENT_DOCUMENT_UNKNOWN')
        if (qid, did) in seen:
            raise ValueError('JUDGMENT_PAIR_DUPLICATE')
        seen.add((qid, did))
        for key in ('work_step', 'risk_factor', 'accident_type', 'current_measure'):
            expected = lookup[did][key]
            if row[key] != ('' if expected is None else expected):
                raise ValueError('JUDGMENT_CONTENT_MISMATCH')
        relevance = row['relevance'].strip()
        stats = summary[qid]
        stats['candidate_count'] += 1
        if relevance == '':
            field = 'pending_review_count' if row['notes'].strip() else 'unjudged_count'
            stats[field] += 1
        elif relevance in labels:
            labels[relevance] += 1
            stats['labeled_count'] += 1
        else:
            raise ValueError('RELEVANCE_MUST_BE_0_1_2_OR_EMPTY')
    complete = []
    for qid, stats in summary.items():
        stats['candidate_labels_complete'] = stats['candidate_count'] > 0 and stats['labeled_count'] == stats['candidate_count']
        if stats['candidate_labels_complete']:
            complete.append(qid)
    return {
        'query_count': len(queries), 'candidate_count': len(judgments),
        'label_counts': labels,
        'pending_review_count': sum(s['pending_review_count'] for s in summary.values()),
        'unjudged_count': sum(s['unjudged_count'] for s in summary.values()),
        'complete_candidate_query_count': len(complete),
        'candidate_label_coverage': len(complete) / len(queries),
        'all_provided_queries_labeled': len(complete) == len(queries),
        'per_query': summary,
        'performance_metrics_calculated': False,
        'relevance_correctness_verified': False,
        'serving_filter_applied': False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read-only evaluation handoff check; never relabels or ranks.')
    parser.add_argument('--queries', required=True, type=Path)
    parser.add_argument('--judgments', required=True, type=Path)
    parser.add_argument('--documents', required=True, type=Path)
    parser.add_argument('--corpus-sha256', required=True, help='Hash recorded when the candidate set was produced.')
    args = parser.parse_args(argv)
    try:
        docs, sha = read_corpus_snapshot(args.documents)
        if sha != args.corpus_sha256:
            raise ValueError('CORPUS_VERSION_MISMATCH')
        queries, qsha = read_csv_snapshot(args.queries, QUERY_COLUMNS)
        judgments, jsha = read_csv_snapshot(args.judgments, JUDGMENT_COLUMNS)
        report = inspect_labels(queries, judgments, docs)
        report.update(corpus_sha256=sha, queries_sha256=qsha, judgments_sha256=jsha)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, TypeError, DomainError):
        # Do not log private text, CSV rows, filesystem paths or exception repr.
        print(json.dumps({'status': 'invalid_handoff', 'source_files_modified': False}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
