"""Read one bounded JSONL snapshot; hash the exact bytes actually parsed."""
import hashlib
import json
from pathlib import Path
from .errors import DomainError

MAX_CORPUS_BYTES = 64 * 1024 * 1024
MAX_DOCUMENTS = 50000


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _constant(value):
    raise ValueError('Non-finite JSON constant')


def read_corpus_snapshot(path):
    """No second file read between digest calculation and document loading.

    This validates transport/shape, not relevance or safety. Original values,
    nulls, document order and analysis-owned ranking inputs remain unchanged.
    """
    try:
        path = Path(path)
        if not path.is_file():
            raise ValueError('Not a regular file')
        with path.open('rb') as stream:
            payload = stream.read(MAX_CORPUS_BYTES + 1)
        return parse_corpus_snapshot(payload)
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise DomainError('SEARCH_CORPUS_MISMATCH',
                          '검색 자료 파일의 형식·크기·접근 권한을 확인하세요.', 503) from exc


def parse_corpus_snapshot(payload):
    """Validate the same immutable bytes when reading a private transfer archive."""
    try:
        if not isinstance(payload, bytes):
            raise ValueError('Expected bytes')
        if not payload or len(payload) > MAX_CORPUS_BYTES:
            raise ValueError('Invalid corpus size')
        documents = []
        for line in payload.decode('utf-8').splitlines():
            if not line.strip():
                continue
            item = json.loads(line, object_pairs_hook=_object, parse_constant=_constant)
            if not isinstance(item, dict) or len(documents) >= MAX_DOCUMENTS:
                raise ValueError('Invalid document shape/count')
            documents.append(item)
        if not documents:
            raise ValueError('Empty corpus')
        return documents, hashlib.sha256(payload).hexdigest()
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise DomainError('SEARCH_CORPUS_MISMATCH',
                          '검색 자료 파일의 형식·크기·접근 권한을 확인하세요.', 503) from exc
