"""Original XLSX preparation contract; all workbooks below contain synthetic facts."""
import copy
import hashlib
import json
import os
from pathlib import Path
import types

import pytest
from app.ingest import HEADERS, load_bundle, ingest
from app.db import Database
from app.migration import backup_snapshot
from app.corpus_snapshot import read_corpus_snapshot
from scripts import prepare_search_source as prep
from scripts.server_transfer import validate_pair


@pytest.fixture
def analysis_repo():
    path = os.environ.get('BACKEND_PREPROCESS_TEST_REPO')
    if not path:
        pytest.skip('Set BACKEND_PREPROCESS_TEST_REPO to a Git repo with the reviewed analysis object.')
    prep.load_preprocessor(path)
    return Path(path)


@pytest.fixture
def workbook(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.active.title = '합성 원본'
    book.active.append(HEADERS)
    first = ['SYN-001', '  가상 운반  ', '가상 충돌', '가상 유형', None, ' 가상 대책 ', '미평가', None]
    book.active.append(first)
    book.active.append(['SYN-002', *first[1:]])
    book.active.append(['SYN-003', '가상 점검', '가상 낙하', '가상 유형', '확인 안 됨', None, None, None])
    source = tmp_path / '합성 원본.xlsx'
    book.save(source)
    return source


def test_actual_reviewed_preprocessor_roundtrip_and_ingestion(analysis_repo, workbook, tmp_path):
    original = workbook.read_bytes()
    report = prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=tmp_path / 'private')
    folder = Path(report['output_dir'])
    assert report['source_record_count'] == 3
    assert report['document_count'] == 2 and report['merged_duplicate_rows'] == 1
    assert report['preprocessing_blob'] == prep.PREPROCESS_BLOB
    assert not report['database_imported'] and not report['search_connected']
    assert not report['relevance_or_safety_validated']
    assert workbook.read_bytes() == (folder / 'original.xlsx').read_bytes() == original
    assert report['source_sha256'] == hashlib.sha256(original).hexdigest()
    bundle = load_bundle(folder / 'source-bundle.json')
    assert bundle['source_name'] == workbook.name
    assert bundle['records'][0]['작업 단계'] == '  가상 운반  '
    assert bundle['records'][0]['현재 안전조치'] is None
    docs, digest = read_corpus_snapshot(folder / 'risk_documents.jsonl')
    assert digest == report['corpus_sha256']
    assert docs[0]['source_records'] == [{'source_id': 'SYN-001', 'source_row': 2},
                                         {'source_id': 'SYN-002', 'source_row': 3}]
    assert docs[0]['metadata']['work_step'] == '가상 운반'
    assert docs[0]['metadata']['current_measure'] is None
    assert docs[1]['metadata']['additional_measure'] is None
    db = Database.for_test(tmp_path / 'source.sqlite3')
    try:
        db.initialize()
        assert ingest(db, bundle)['inserted'] == 3
        assert ingest(db, bundle)['inserted'] == 0
        assert validate_pair(backup_snapshot(db), docs, report['source_sha256'])['source_record_count'] == 3
    finally:
        db.close()
    again = prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=tmp_path / 'private')
    assert again['output_dir'] != report['output_dir']
    assert again['source_sha256'] == report['source_sha256']
    assert again['corpus_sha256'] == report['corpus_sha256']


@pytest.mark.parametrize('kind', ['formula', 'duplicate_id', 'missing_hazard', 'numeric_id', 'extra_column', 'multi_sheet', 'gap'])
def test_invalid_original_never_publishes_or_changes_source(kind, analysis_repo, workbook, tmp_path):
    import openpyxl
    book = openpyxl.load_workbook(workbook)
    if kind == 'formula': book.active['E2'] = '=1+1'
    elif kind == 'duplicate_id': book.active['A3'] = 'SYN-001'
    elif kind == 'missing_hazard': book.active['C2'] = None
    elif kind == 'numeric_id': book.active['A2'] = 1
    elif kind == 'extra_column': book.active['I2'] = 'unsupported'
    elif kind == 'multi_sheet': book.create_sheet('second')
    elif kind == 'gap': book.active.insert_rows(3)
    book.save(workbook)
    original = workbook.read_bytes()
    folder = tmp_path / 'private'
    with pytest.raises(ValueError):
        prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=folder)
    assert workbook.read_bytes() == original
    assert not folder.exists() or list(folder.iterdir()) == []


def test_changed_output_rejected_by_original_mapping(analysis_repo, workbook, tmp_path, monkeypatch):
    module = prep.load_preprocessor(analysis_repo)
    actual = module.build_documents
    def changed(frame):
        documents = copy.deepcopy(actual(frame))
        documents[0]['metadata']['additional_measure'] = 'invented source content'
        return documents
    module.build_documents = changed
    monkeypatch.setattr(prep, 'load_preprocessor', lambda repo: module)
    with pytest.raises(ValueError, match='does not match'):
        prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=tmp_path / 'private')
    assert list((tmp_path / 'private').iterdir()) == []


def test_git_output_rejected(analysis_repo, workbook, tmp_path):
    parent = tmp_path / 'repository'
    parent.mkdir()
    (parent / '.git').write_text('gitdir: elsewhere')
    with pytest.raises(ValueError, match='outside Git'):
        prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=parent / 'raw')
    assert not (parent / 'raw').exists()


def test_unreadable_size_bundle_never_published(analysis_repo, workbook, tmp_path, monkeypatch):
    monkeypatch.setattr(prep, 'MAX_BUNDLE_BYTES', 1)
    with pytest.raises(ValueError, match='ingestion size limit'):
        prep.prepare(workbook, analysis_repo=analysis_repo, output_dir=tmp_path / 'private')
    assert list((tmp_path / 'private').iterdir()) == []


def test_unreviewed_git_bytes_never_execute(tmp_path, monkeypatch):
    monkeypatch.setattr(prep.subprocess, 'run', lambda *a, **kw: types.SimpleNamespace(
        returncode=0, stdout=b"raise AssertionError('must not run')"))
    with pytest.raises(ValueError, match='reviewed Git object'):
        prep.load_preprocessor(tmp_path)


def test_cli_error_does_not_print_source_values(tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise ValueError('sensitive-original-cell-value')
    monkeypatch.setattr(prep, 'prepare', fail)
    with pytest.raises(SystemExit) as exc:
        prep.main(['--source', str(tmp_path / 'source.xlsx'), '--analysis-repo', str(tmp_path),
                   '--output-dir', str(tmp_path / 'private')])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert 'sensitive-original-cell-value' not in captured.out + captured.err
    assert 'No DB or runtime change' in captured.err
