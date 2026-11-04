"""Synthetic validation tests only: no human labels or corporate data in Git."""
import copy
import csv
import hashlib
import io
import json
import pytest
from app.corpus_snapshot import read_corpus_snapshot
from app.errors import DomainError
from app.evaluation_handoff import (inspect_labels, read_csv_snapshot, main,
                                    QUERY_COLUMNS, JUDGMENT_COLUMNS)


@pytest.fixture
def evaluation():
    docs = [{'document_id': 'DOC-00001', 'metadata': {
        'work_step': '가상 작업', 'risk_factor': '가상 위험',
        'accident_type': None, 'current_measure': None}}]
    queries = [{'query_id': 'Q1', 'query': '가상질의1'}, {'query_id': 'Q2', 'query': '가상질의2'}]
    rows = [dict(query_id=q['query_id'], query=q['query'], document_id='DOC-00001',
        work_step='가상 작업', risk_factor='가상 위험', accident_type='', current_measure='',
        relevance='0' if i == 0 else '', notes='' if i == 0 else '판단 근거 부족')
        for i, q in enumerate(queries)]
    return queries, rows, docs


def csv_bytes(rows, columns):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader(); writer.writerows(rows)
    return stream.getvalue().encode('utf-8-sig')


def test_pending_is_not_zero_or_one_and_query_pairs_independent(evaluation):
    before = copy.deepcopy(evaluation)
    result = inspect_labels(*evaluation)
    assert result['label_counts'] == {'0': 1, '1': 0, '2': 0}
    assert result['pending_review_count'] == 1
    assert result['candidate_label_coverage'] == 0.5
    assert not result['all_provided_queries_labeled']
    assert not result['performance_metrics_calculated']
    assert not result['relevance_correctness_verified']
    assert not result['serving_filter_applied']
    assert evaluation == before


def test_blank_without_note_is_unjudged(evaluation):
    evaluation[1][1]['notes'] = ''
    result = inspect_labels(*evaluation)
    assert result['unjudged_count'] == 1 and result['pending_review_count'] == 0


@pytest.mark.parametrize('label', ['0', '1', '2'])
def test_label_values_preserved(evaluation, label):
    evaluation[1][1]['relevance'] = label
    result = inspect_labels(*evaluation)
    assert result['all_provided_queries_labeled']
    assert result['pending_review_count'] == 0
    assert result['label_counts'][label] >= 1


@pytest.mark.parametrize('bad', ['3', '-1', '0.0', 'NaN', 'True', '보류', 'high'])
def test_invalid_relevance_not_coerced(evaluation, bad):
    evaluation[1][1]['relevance'] = bad
    with pytest.raises(ValueError, match='RELEVANCE'):
        inspect_labels(*evaluation)


@pytest.mark.parametrize('mutation', ['pair_duplicate', 'query_duplicate', 'unknown_query',
    'wrong_query', 'unknown_document', 'wrong_risk', 'wrong_measure', 'missing_column', 'null_label'])
def test_bad_handoff_rejected(evaluation, mutation):
    queries, rows, docs = evaluation
    if mutation == 'pair_duplicate': rows.append(copy.deepcopy(rows[0]))
    elif mutation == 'query_duplicate': queries.append(copy.deepcopy(queries[0]))
    elif mutation == 'unknown_query': rows[0]['query_id'] = 'missing'
    elif mutation == 'wrong_query': rows[0]['query'] = 'different'
    elif mutation == 'unknown_document': rows[0]['document_id'] = 'DOC-00099'
    elif mutation == 'wrong_risk': rows[0]['risk_factor'] = 'invented'
    elif mutation == 'wrong_measure': rows[0]['current_measure'] = 'invented'
    elif mutation == 'missing_column': del rows[0]['notes']
    elif mutation == 'null_label': rows[0]['relevance'] = None
    with pytest.raises(ValueError): inspect_labels(queries, rows, docs)


def test_query_without_candidates_is_not_complete(evaluation):
    evaluation[0].append({'query_id': 'Q3', 'query': '다른 가상질의'})
    result = inspect_labels(*evaluation)
    assert result['per_query']['Q3']['candidate_count'] == 0
    assert result['per_query']['Q3']['candidate_labels_complete'] is False
    assert result['candidate_label_coverage'] == pytest.approx(1 / 3)


def test_cli_read_only_and_provenance(evaluation, tmp_path, capsys):
    queries, rows, docs = evaluation
    q, j, d = (tmp_path / name for name in ('queries.csv', 'judgments.csv', 'docs.jsonl'))
    q.write_bytes(csv_bytes(queries, QUERY_COLUMNS)); j.write_bytes(csv_bytes(rows, JUDGMENT_COLUMNS))
    d.write_text('\n'.join(json.dumps(doc, ensure_ascii=False) for doc in docs), encoding='utf-8')
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (q, j, d)}
    assert main(['--queries', str(q), '--judgments', str(j), '--documents', str(d), '--corpus-sha256', hashes[d]]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['pending_review_count'] == 1
    assert '가상질의' not in json.dumps(report, ensure_ascii=False)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (q, j, d)} == hashes
    assert main(['--queries', str(q), '--judgments', str(j), '--documents', str(d), '--corpus-sha256', '0'*64]) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'invalid_handoff'


@pytest.mark.parametrize('text', ['query_id,query,query\na,b,c\n', 'query_id,query\na\n', 'query_id,query\na,b,c\n', ''])
def test_malformed_csv_rejected(tmp_path, text):
    p = tmp_path/'bad.csv'; p.write_text(text)
    with pytest.raises(ValueError): read_csv_snapshot(p, QUERY_COLUMNS)


@pytest.mark.parametrize('payload', [b'', b'[]', b'null', b'{"x":1,"x":2}', b'{"x":NaN}', b'{', b'\xff', b' \n '])
def test_malformed_corpus_rejected(tmp_path, payload):
    p = tmp_path/'bad.jsonl'; p.write_bytes(payload)
    with pytest.raises(DomainError) as exc: read_corpus_snapshot(p)
    assert exc.value.code == 'SEARCH_CORPUS_MISMATCH'


def test_exact_bytes_and_nulls_preserved(tmp_path):
    p = tmp_path/'docs.jsonl'; payload = b'{"x": null}\r\n\r\n{"y":""}\n'; p.write_bytes(payload)
    docs, sha = read_corpus_snapshot(p)
    assert docs == [{'x': None}, {'y': ''}]
    assert sha == hashlib.sha256(payload).hexdigest()


def test_bounded_read_and_count(tmp_path, monkeypatch):
    import app.corpus_snapshot as mod
    p = tmp_path/'docs.jsonl'; p.write_bytes(b'{"x":1}\n{"x":2}\n')
    monkeypatch.setattr(mod, 'MAX_CORPUS_BYTES', 8)
    with pytest.raises(DomainError): mod.read_corpus_snapshot(p)
    monkeypatch.setattr(mod, 'MAX_CORPUS_BYTES', 1024)
    monkeypatch.setattr(mod, 'MAX_DOCUMENTS', 1)
    with pytest.raises(DomainError): mod.read_corpus_snapshot(p)


def test_missing_file_redacted(tmp_path):
    with pytest.raises(DomainError) as exc: read_corpus_snapshot(tmp_path/'private-name.jsonl')
    assert 'private-name' not in exc.value.message
