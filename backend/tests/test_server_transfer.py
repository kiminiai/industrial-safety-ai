"""Synthetic private transfer tests. These do not claim a real server migration."""
import hashlib
import json
from pathlib import Path
import zipfile
import pytest
from app.access_store import AccessStore
from app.access_backup import snapshot as access_snapshot
from app.analysis_search import FIELDS, normalized
from app.migration import backup_snapshot
from scripts import server_transfer as transfer


@pytest.fixture
def source(client, source_bundle, tmp_path, assessment_payload):
    response = client.post('/api/v1/assessments', json=assessment_payload,
                           headers={'Idempotency-Key': 'synthetic-transfer-save'})
    assert response.status_code == 201, response.json()
    docs = []
    for index, row in enumerate(source_bundle['records'], 2):
        meta = {key: normalized(row[column]) for key, column in FIELDS.items()}
        meta['source_type'] = 'company_risk_assessment'
        docs.append({'document_id': f'DOC-{index:05d}', 'metadata': meta,
                     'source_ids': [row['관리번호']], 'source_count': 1,
                     'source_records': [{'source_id': row['관리번호'], 'source_row': index}],
                     'search_text_work': f"작업 단계: {meta['work_step']}",
                     'search_text_work_risk': f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}"})
    corpus = tmp_path / 'original.jsonl'
    corpus.write_bytes(''.join(json.dumps(doc, ensure_ascii=False) + '\r\n' for doc in docs).encode())
    return client.app.state.repository.db, {
        'corpus': corpus, 'source_sha': source_bundle['sha256'], 'output_dir': tmp_path / 'private'}


def test_export_copies_exact_source_and_saved_records_without_modifying_db(source):
    db, kwargs = source
    before = backup_snapshot(db)
    first = transfer.export_bundle(db, **kwargs)
    second = transfer.export_bundle(db, **kwargs)
    assert first['bundle_file'] != second['bundle_file']
    assert backup_snapshot(db) == before
    with zipfile.ZipFile(first['bundle_file']) as archive:
        assert archive.read('risk_documents.jsonl') == kwargs['corpus'].read_bytes()
        assert json.loads(archive.read('database.json')) == before
        assert set(archive.namelist()) == {'manifest.json', 'risk_documents.jsonl', 'database.json'}
    assert first['verified'] and first['document_count'] == 2
    assert first['table_counts']['assessments'] == 1
    assert not any(first[k] for k in ('restored', 'database_written', 'model_inference_tested', 'live_workflow_tested'))


def rewrite_archive(path, change):
    with zipfile.ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files['manifest.json'])
    if change == 'bytes':
        files['database.json'] += b' '
    elif change == 'extra':
        files['../private-config.json'] = b'{}'
    elif change == 'sha':
        manifest['source_sha256'] = 'b' * 64
    elif change == 'count':
        manifest['document_count'] = 100
    else:
        docs = [json.loads(line) for line in files['risk_documents.jsonl'].splitlines()]
        if change == 'missing':
            docs.pop()
        elif change == 'wrong_row':
            docs[0]['source_records'][0]['source_row'] = 3
        elif change == 'wrong_text':
            docs[0]['metadata']['additional_measure'] = 'tampered'
        elif change == 'duplicate':
            docs.append(docs[0])
        files['risk_documents.jsonl'] = '\n'.join(json.dumps(d) for d in docs).encode()
        data = files['risk_documents.jsonl']
        manifest['files']['risk_documents.jsonl'] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        manifest['corpus_sha256'] = hashlib.sha256(data).hexdigest()
        manifest['document_count'] = len(docs)
    files['manifest.json'] = json.dumps(manifest).encode()
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)


@pytest.mark.parametrize('change', ['bytes', 'extra', 'sha', 'count', 'missing', 'wrong_row', 'wrong_text', 'duplicate'])
def test_offline_verifier_rejects_damage_and_mismatched_source_without_writes(source, change, monkeypatch):
    db, kwargs = source
    result = transfer.export_bundle(db, **kwargs)
    path = Path(result['bundle_file'])
    rewrite_archive(path, change)
    before = path.read_bytes()
    monkeypatch.setattr(transfer, 'Database', lambda *a: pytest.fail('Offline verifier accessed DB'))
    with pytest.raises(ValueError):
        transfer.verify_bundle(path)
    assert path.read_bytes() == before


def test_rejects_git_destination_before_reading_source_or_database(tmp_path):
    root = tmp_path / 'checkout'
    root.mkdir()
    (root / '.git').write_text('gitdir: private-worktree')
    with pytest.raises(ValueError, match='outside Git'):
        transfer.export_bundle(None, corpus=tmp_path / 'missing', source_sha='a' * 64, output_dir=root / 'backups')
    assert not (root / 'backups').exists()


def test_wrong_source_creates_no_bundle(source):
    db, kwargs = source
    kwargs['source_sha'] = 'f' * 64
    with pytest.raises(ValueError):
        transfer.export_bundle(db, **kwargs)
    assert list(kwargs['output_dir'].iterdir()) == []


def test_optional_access_database_preserves_source_without_enabling_auth(source, tmp_path):
    db, kwargs = source
    access = AccessStore('sqlite:///' + str(tmp_path / 'access.sqlite'), test=True)
    try:
        access.initialize()
        access.create_user('synthetic', 'synthetic-password-only', '합성', 'admin')
        before = access_snapshot(access)
        result = transfer.export_bundle(db, **kwargs, access_store=access)
        with zipfile.ZipFile(result['bundle_file']) as archive:
            assert json.loads(archive.read('access-database.json')) == before
        assert access_snapshot(access) == before
        assert result['access_table_counts']['service_users'] == 1
        assert not result['restored']
    finally:
        access.engine.dispose()


def test_offline_cli_reports_only_integrity_metadata(source, monkeypatch, capsys):
    db, kwargs = source
    result = transfer.export_bundle(db, **kwargs)
    monkeypatch.setattr(transfer, 'Database', lambda *a: pytest.fail('Offline verifier accessed DB'))
    assert transfer.main(['verify', '--bundle', result['bundle_file']]) == 0
    output = capsys.readouterr().out
    assert json.loads(output)['verified']
    assert '가상' not in output and 'password' not in output and 'SYN-' not in output


def test_cli_failure_redacts_private_content(tmp_path, capsys):
    path = tmp_path / 'broken.zip'
    path.write_bytes(b'private-details')
    assert transfer.main(['verify', '--bundle', str(path)]) == 2
    assert 'private-details' not in capsys.readouterr().out
