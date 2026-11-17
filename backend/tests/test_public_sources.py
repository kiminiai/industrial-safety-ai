import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.public_sources import PublicSource, stage_public_source
from app.errors import DomainError

BASE = dict(source_id='SYN-001', title='합성 사고사례', publisher='가상 기관',
            source_url='https://example.invalid/reference/1', usage='common', content_kind='accident_case')


@pytest.mark.parametrize(('usage', 'purpose', 'expected'), [
    ('common', 'risk_assessment', 'extract_after_staging'), ('common', 'tbm', 'extract_after_staging'),
    ('risk_assessment', 'risk_assessment', 'extract_after_staging'), ('risk_assessment', 'tbm', 'exclude'),
    ('tbm', 'risk_assessment', 'exclude'), ('tbm', 'tbm', 'extract_after_staging'),
])
def test_usage_routing(usage, purpose, expected):
    source = PublicSource(**(BASE | dict(usage=usage, logistics_applicability='applicable',
                                        reuse_review='allowed', reuse_basis='합성 테스트 허용 근거')))
    result = source.routing(purpose)
    assert result['decision'] == expected and result['generation_ready'] is False


@pytest.mark.parametrize(('patch', 'expected'), [
    ({}, 'needs_review'), ({'reuse_review': 'prohibited'}, 'exclude'),
    ({'logistics_applicability': 'out_of_scope'}, 'exclude'),
    ({'content_kind': 'video_link'}, 'reference_only'), ({'content_kind': 'background_statistic'}, 'reference_only'),
    ({'content_kind': 'image_dataset'}, 'reference_only'), ({'reuse_review': 'reference_only'}, 'reference_only'),
    ({'reuse_review': 'allowed', 'logistics_applicability': 'applicable'}, 'needs_review'),
])
def test_classification_is_not_ingestion_permission(patch, expected):
    assert PublicSource(**(BASE | patch)).routing('tbm')['decision'] == expected


@pytest.mark.parametrize('url', ['file:///tmp/source', 'https://name:password@example.invalid/',
                               'https://example.invalid/?serviceKey=secret', 'https://example.invalid/?TOKEN=secret',
                               'https://example.invalid/?sig=signed-secret', 'not-a-url'])
def test_secret_or_nonpublic_url_rejected(url):
    with pytest.raises(ValidationError):
        PublicSource(**(BASE | {'source_url': url}))


@pytest.mark.parametrize('patch', [{'usage': 'all'}, {'source_id': '../escape'}, {'generation_ready': True},
                                  {'reuse_basis': ' '}, {'title': ' '}])
def test_invalid_manifest_rejected(patch):
    with pytest.raises(ValidationError):
        PublicSource(**(BASE | patch))


def test_shared_bytes_stored_once_and_replays_preserve_original(tmp_path):
    original = tmp_path / 'raw.txt'
    data = '합성 원문\n줄바꿈 그대로'.encode()
    original.write_bytes(data)
    source = PublicSource(**BASE)
    root = tmp_path / 'private'
    first = stage_public_source(source, original, root)
    second = stage_public_source(source, original, root)
    third = stage_public_source(PublicSource(**(BASE | {'source_id': 'SYN-002'})), original, root)
    assert first['created_raw'] is True
    assert second['created_raw'] is third['created_raw'] is False
    assert len(list(root.glob('*.bin'))) == 1
    assert len(list(root.glob('*.json'))) == 2
    assert original.read_bytes() == data
    manifest = json.loads((root / first['manifest_filename']).read_text(encoding='utf-8'))
    assert manifest['usage_label'] == '공통'
    assert manifest['raw_sha256'] == hashlib.sha256(data).hexdigest()
    assert not manifest['api_called'] and not manifest['db_ingested'] and not manifest['generation_ready']


def test_changed_license_keeps_old_manifest_and_same_raw(tmp_path):
    p = tmp_path / 'raw.csv'; p.write_bytes(b'header\nsynthetic')
    root = tmp_path / 'private'
    first = stage_public_source(PublicSource(**BASE), p, root)
    second = stage_public_source(PublicSource(**(BASE | {'reuse_review': 'reference_only'})), p, root)
    assert first['manifest_filename'] != second['manifest_filename']
    assert len(list(root.glob('*.bin'))) == 1 and len(list(root.glob('*.json'))) == 2


def test_expected_digest_failure_leaves_no_output(tmp_path):
    p = tmp_path / 'raw'; p.write_bytes(b'synthetic')
    with pytest.raises(DomainError) as exc:
        stage_public_source(PublicSource(**(BASE | {'expected_sha256': '0' * 64})), p, tmp_path / 'private')
    assert exc.value.code == 'RAW_HASH_MISMATCH'
    assert not (tmp_path / 'private').exists()


def test_existing_corrupt_blob_never_overwritten(tmp_path):
    p = tmp_path / 'raw'; p.write_bytes(b'synthetic')
    root = tmp_path / 'private'; root.mkdir()
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    blob = root / f'{sha}.bin'; blob.write_bytes(b'corrupt')
    with pytest.raises(DomainError) as exc:
        stage_public_source(PublicSource(**BASE), p, root)
    assert exc.value.code == 'ASSET_CONFLICT' and blob.read_bytes() == b'corrupt'


def test_blank_or_large_file_does_not_stage(tmp_path, monkeypatch):
    p = tmp_path / 'empty'; p.write_bytes(b'')
    with pytest.raises(DomainError):
        stage_public_source(PublicSource(**BASE), p, tmp_path / 'private')
    monkeypatch.setattr('app.public_sources.MAX_RAW_BYTES', 4)
    p.write_bytes(b'12345')
    with pytest.raises(DomainError):
        stage_public_source(PublicSource(**BASE), p, tmp_path / 'private')
    assert not (tmp_path / 'private').exists()


def test_symlinks_rejected(tmp_path):
    raw = tmp_path / 'raw'; raw.write_bytes(b'synthetic')
    link = tmp_path / 'link'
    try:
        link.symlink_to(raw)
    except OSError as exc:
        if getattr(exc, 'winerror', None) == 1314:
            pytest.skip('OS symlink privilege unavailable; symlink protection NOT verified')
        raise
    with pytest.raises(DomainError):
        stage_public_source(PublicSource(**BASE), link, tmp_path / 'private')
    dest = tmp_path / 'actual'; dest.mkdir()
    root = tmp_path / 'symlink-dir'; root.symlink_to(dest, target_is_directory=True)
    with pytest.raises(DomainError):
        stage_public_source(PublicSource(**BASE), raw, root)


def test_cli_has_no_claim_of_api_or_db_success(tmp_path):
    p = tmp_path / 'raw.txt'; p.write_bytes(b'synthetic')
    metadata = tmp_path / 'manifest.json'; metadata.write_text(json.dumps(BASE), encoding='utf-8')
    result = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'app.public_sources', '--manifest', str(metadata),
                             '--input', str(p), '--archive-dir', str(tmp_path / 'private')], capture_output=True, text=True,encoding='utf-8')
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output['api_called'] is output['db_ingested'] is output['generation_ready'] is False
