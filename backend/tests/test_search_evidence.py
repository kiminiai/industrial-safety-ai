import hashlib
import json

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app import search_evidence as evidence
from app import risk_candidate_api as api


@pytest.fixture
def enabled(tmp_path, monkeypatch):
    monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_ENABLED', '1')
    monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_DIR', str(tmp_path))
    return tmp_path


def result():
    return {'query': 'SYNTHETIC-WORK-ONLY', 'snapshot_id': 'synthetic-snapshot',
            'items': [{'rank': 1, 'candidate_id': 'synthetic-candidate', 'hazard': 'SYNTHETIC-HAZARD'}],
            'external_references': {'public_media_links': []},
            'diagnostics': {'documents': [{'rank': 1, 'selected': True}]}}


def test_default_off_does_not_write(enabled, monkeypatch):
    monkeypatch.delenv('SAFEMATE_SEARCH_EVIDENCE_ENABLED')
    assert evidence.capture(result(), 'synthetic-request') == 'disabled'
    assert not list(enabled.iterdir())


def test_exact_original_and_request_link_preserved_without_overwrite(enabled):
    original = result()
    before = json.dumps(original)
    assert evidence.capture(original, 'synthetic-request') == 'saved'
    assert evidence.capture(original, 'synthetic-request') == 'saved'
    paths = list(enabled.glob('*.json'))
    assert len(paths) == 2
    assert paths[0].name != paths[1].name
    for path in paths:
        packet = json.loads(path.read_bytes())
        assert packet['response'] == original and packet['request_id'] == 'synthetic-request'
        raw = json.dumps(original, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
        assert packet['response_sha256'] == hashlib.sha256(raw).hexdigest()
        assert not packet['quality_scored'] and not packet['participant_identity_verified']
        assert 'SYNTHETIC' not in path.name
    assert json.dumps(original) == before


@pytest.mark.parametrize('kind', ['missing', 'relative', 'git', 'sync', 'full', 'oversize', 'request'])
def test_unsafe_or_unavailable_capture_fails_closed(enabled, monkeypatch, kind):
    body, rid = result(), 'synthetic-request'
    if kind == 'missing':
        monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_DIR', str(enabled / 'missing'))
    elif kind == 'relative':
        monkeypatch.setenv('SAFEMATE_SEARCH_EVIDENCE_DIR', 'relative')
    elif kind == 'git':
        (enabled / '.git').write_text('gitdir: synthetic')
    elif kind == 'sync':
        monkeypatch.setenv('OneDrive', str(enabled))
    elif kind == 'full':
        monkeypatch.setattr(evidence, 'MAX_FILES', 0)
    elif kind == 'oversize':
        monkeypatch.setattr(evidence, 'MAX_BYTES', 1)
    else:
        rid = None
    assert evidence.capture(body, rid) == 'unavailable'
    assert not list(enabled.glob('*.json'))


def test_capture_io_failure_never_changes_response_or_leaks_details(enabled, monkeypatch, caplog):
    from pathlib import Path
    original = Path.open
    def broken(self, *args, **kwargs):
        if args and args[0] == 'xb':
            raise OSError('SYNTHETIC-PRIVATE-PATH')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', broken)
    assert evidence.capture(result(), 'synthetic-request') == 'unavailable'
    assert 'SYNTHETIC-PRIVATE-PATH' not in caplog.text


def test_route_preserves_top5_diagnostics_and_snapshot(enabled, monkeypatch):
    original = result()
    monkeypatch.setattr(api, 'risk_candidates', lambda *args: original)
    app = FastAPI()
    @app.middleware('http')
    async def request_identity(request, next_handler):
        request.state.request_id = 'synthetic-request'
        return await next_handler(request)
    router = APIRouter()
    api.install_risk_candidate_routes(router, None, lambda: None)
    app.include_router(router)
    with TestClient(app) as client:
        response = client.post('/search/risk-candidates', json={'query': 'synthetic'})
    assert response.status_code == 200 and response.json() == original
    assert response.headers['X-Search-Evidence-Status'] == 'saved'
    assert response.headers['Cache-Control'] == 'no-store'
    assert len(list(enabled.glob('*.json'))) == 1
