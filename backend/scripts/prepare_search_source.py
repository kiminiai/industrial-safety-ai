"""Prepare an original XLSX for ingestion and E5 using unchanged reviewed analysis code.

No database, model inference, Git checkout, network request or runtime change.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
from uuid import uuid4
import zipfile
from xml.etree import ElementTree as ET

from app.corpus_snapshot import parse_corpus_snapshot
from app.ingest import load_xlsx, validate_source_bundle, canonical
from app.errors import DomainError
from scripts.server_transfer import private_folder, validate_pair

ANALYSIS_COMMIT = 'ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2'
PREPROCESS_PATH = 'src/preprocessing/build_documents.py'
PREPROCESS_BLOB = '72d88aaa0f980cf67ecf2e824435fc060088195f'
MAX_SOURCE_BYTES = 25 * 1024 * 1024
MAX_BUNDLE_BYTES = 25 * 1024 * 1024  # Must remain readable by app.ingest.load_bundle.


def load_preprocessor(repo):
    """Read the pinned Git object, not the other position's working files."""
    repo = Path(repo).resolve()
    result = subprocess.run(
        ['git', '--no-replace-objects', '-C', str(repo), 'show',
         ANALYSIS_COMMIT + ':' + PREPROCESS_PATH],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False,
        env={**os.environ, 'GIT_NO_REPLACE_OBJECTS': '1'})
    if result.returncode:
        raise ValueError('Reviewed analysis Git object is missing; fetch feature/data-analysis first.')
    code = result.stdout
    blob = hashlib.sha1(b'blob ' + str(len(code)).encode() + b'\0' + code).hexdigest()
    if blob != PREPROCESS_BLOB:
        raise ValueError('Preprocessing code differs from the reviewed Git object.')
    module = types.ModuleType('_reviewed_source_preprocessor')
    module.__file__ = str(repo / PREPROCESS_PATH)
    exec(compile(code, module.__file__, 'exec'), module.__dict__)
    return module


def prepare(source, *, analysis_repo, output_dir):
    source = Path(source)
    if source.is_symlink() or not source.is_file() or source.suffix.lower() != '.xlsx':
        raise ValueError('Provide a regular original XLSX file.')
    with source.open('rb') as stream:
        payload = stream.read(MAX_SOURCE_BYTES + 1)
    if not payload or len(payload) > MAX_SOURCE_BYTES:
        raise ValueError('Original XLSX is empty or exceeds 25 MiB.')
    module = load_preprocessor(analysis_repo)
    folder = private_folder(output_dir)
    # Only a new child of the resolved, caller-specified private folder is temporary.
    with tempfile.TemporaryDirectory(prefix='.preparing-', dir=folder) as temp:
        staging = Path(temp).resolve()
        if staging.parent != folder:
            raise ValueError('Temporary output escaped the selected private folder.')
        original = staging / 'original.xlsx'
        original.write_bytes(payload)
        bundle = load_xlsx(original)
        bundle['source_name'] = source.name
        rows, source_sha = validate_source_bundle(bundle)
        frame = module.load_data(original)
        documents = module.build_documents(frame)
        corpus = ''.join(json.dumps(d, ensure_ascii=False) + '\n' for d in documents).encode('utf-8')
        parsed, corpus_sha = parse_corpus_snapshot(corpus)
        # The mapping below exists only for the pure validator; no database IDs are exported.
        source_map = {'tables': {
            'source_documents': [{'document_id': 'validation-only', 'sha256': source_sha,
                                  'record_count': len(rows)}],
            'source_records': [{'document_id': 'validation-only', 'source_row': row,
                                'management_id': raw['관리번호'], 'raw_json': canonical(raw)}
                               for row, raw in rows]}}
        counts = validate_pair(source_map, parsed, source_sha)
        bundle_bytes = canonical(bundle).encode('utf-8')
        if len(bundle_bytes) > MAX_BUNDLE_BYTES:
            raise ValueError('Prepared source bundle exceeds the ingestion size limit.')
        (staging / 'source-bundle.json').write_bytes(bundle_bytes)
        (staging / 'risk_documents.jsonl').write_bytes(corpus)
        manifest = {
            'format': 'safemate-prepared-source-v1',
            'created_at': datetime.now(timezone.utc).isoformat(),
            'source_sha256': source_sha, 'corpus_sha256': corpus_sha,
            'analysis_commit': ANALYSIS_COMMIT, 'preprocessing_blob': PREPROCESS_BLOB,
            **counts, 'merged_duplicate_rows': len(rows) - len(parsed),
            'dependency_versions': {name: importlib.metadata.version(name)
                                    for name in ('pandas', 'openpyxl')},
            'files': {name: hashlib.sha256((staging / name).read_bytes()).hexdigest()
                      for name in ('original.xlsx', 'source-bundle.json', 'risk_documents.jsonl')},
            'database_imported': False, 'search_connected': False,
            'relevance_or_safety_validated': False,
        }
        (staging / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        target = folder / ('prepared-' + uuid4().hex)
        staging.rename(target)
    return {'output_dir': str(target), **manifest}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--analysis-repo', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.source, analysis_repo=args.analysis_repo,
                                 output_dir=args.output_dir), ensure_ascii=False))
    except ImportError:
        parser.exit(2, 'Source preparation dependencies missing; install requirements-source.txt.\n')
    except (ValueError, KeyError, TypeError, DomainError, OSError, zipfile.BadZipFile,
            ET.ParseError, subprocess.SubprocessError):
        # Parser/library errors can contain source values or private paths.
        parser.exit(2, 'Source preparation rejected: check the original XLSX, reviewed Git object and private output path. No DB or runtime change.\n')


if __name__ == '__main__':
    main()
