import copy
import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.access_store import AccessStore
from app.db import Database
from app.ingest import ingest
from app.main import create_app
from scripts.export_quality_evidence import collect_quality, write_quality
from test_integrations import FakeLocalModel
from conftest import KEY


def telemetry():
    actor = 'a' * 64
    return {'selection': {'window': {'from_ts': 100, 'to_ts': 200,
        'flow_version': 'assessment-v3-verification', 'ui_version': 'synthetic-ui'},
        'flow_id': 'assessment', 'purpose': 'verification', 'actor_keys': [actor]},
        'attempts': [{'actor_key': actor, 'attempt_id': 'attempt-1', 'flow_id': 'assessment',
            'flow_version': 'assessment-v3-verification', 'ui_version': 'synthetic-ui',
            'result_links': [{'assessment_id': 'assessment-1', 'assessment_version': 1}]}]}


def mock_client(role='developer', missing=None, wrong=None):
    calls = []
    def handler(request):
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith('/login'):
            return httpx.Response(200, json={'access_token': 'private-token', 'user': {'role': role}})
        if path.endswith('/logout'):
            return httpx.Response(200, json={})
        if missing and missing in path:
            return httpx.Response(404)
        if '/revisions/' in path:
            return httpx.Response(200, json={'assessment_id': 'wrong' if wrong == 'revision' else 'assessment-1',
                'version': 1, 'document_state': 'saved',
                'tasks': [{'risk_items': [{'hazard': '동일 이름', 'origin_run_id': 'run-1'},
                    {'hazard': '동일 이름', 'origin_run_id': 'run-1'}, {'hazard': '직접 입력'}]}]})
        return httpx.Response(200, json={'run_id': 'wrong' if wrong == 'run' else 'run-1',
            'contract_version': 'draft-quality-review-v1', 'items': [{'hazard': '원래 위험',
                'proposed_reduction_measures': ['미검토 제안'], 'evidence': []}]})
    return httpx.Client(base_url='https://synthetic.invalid', transport=httpx.MockTransport(handler)), calls


@pytest.mark.parametrize('missing', [None, '/revisions/', '/review'])
def test_preserves_missing_links_raw_originals_and_no_guessed_candidate_matches(missing):
    client, calls = mock_client(missing=missing)
    original = telemetry()
    before = copy.deepcopy(original)
    with client:
        packet = collect_quality(client, {'username': 'developer', 'password': 'private'}, original)
    assert original == before
    assert packet['quality_passed'] is None and not packet['scores_assigned']
    assert not packet['original_search_top5_reconstructed']
    assert calls[-1] == ('POST', '/api/v1/auth/logout')
    assert all(method == 'GET' for method, path in calls if not path.endswith(('/login', '/logout')))
    if missing == '/revisions/':
        assert packet['attempts'][0]['references'][0]['revision_missing']
        assert packet['original_runs'] == {}
    elif missing == '/review':
        assert packet['original_runs'] == {'run-1': None}
    else:
        assert list(packet['original_runs']) == ['run-1']
        assert calls.count(('GET', '/api/v1/drafts/run-1/review')) == 1
        assert packet['original_runs']['run-1']['items'][0]['proposed_reduction_measures'] == ['미검토 제안']


@pytest.mark.parametrize('role,wrong', [('admin', None), ('worker', None), ('developer', 'revision'), ('developer', 'run')])
def test_rejects_role_or_cross_document_response_and_always_revokes_session(role, wrong):
    client, calls = mock_client(role=role, wrong=wrong)
    with client, pytest.raises(ValueError):
        collect_quality(client, {'username': role, 'password': 'private'}, telemetry())
    assert calls[-1] == ('POST', '/api/v1/auth/logout')


def test_no_link_is_unknown_and_unrelated_attempts_cannot_be_exported():
    source = telemetry()
    source['attempts'][0]['result_links'] = []
    client, calls = mock_client()
    with client:
        assert collect_quality(client, {'username': 'd', 'password': 'p'}, source)['attempts'][0]['missing_result_link']
    assert not any(method == 'GET' for method, _ in calls)
    source['attempts'][0]['actor_key'] = 'b' * 64
    client, calls = mock_client()
    with client, pytest.raises(ValueError):
        collect_quality(client, {'username': 'd', 'password': 'p'}, source)
    assert calls[-1][1].endswith('/logout')


def test_private_output_hash_exclusive_creation_and_git_boundary(tmp_path):
    packet = {'quality_passed': None, 'original': '=private text'}
    destination = tmp_path/'private'
    write_quality(packet, destination)
    assert json.loads((destination/'quality-evidence.json').read_text(encoding='utf-8')) == packet
    hashes = json.loads((destination/'sha256.json').read_text())
    assert hashes['quality-evidence.json'] == hashlib.sha256((destination/'quality-evidence.json').read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        write_quality(packet, destination)
    (tmp_path/'repo').mkdir()
    (tmp_path/'repo'/'.git').write_text('gitdir: synthetic')
    with pytest.raises(ValueError, match='outside Git'):
        write_quality(packet, tmp_path/'repo'/'private')


def test_real_api_reads_original_run_and_pinned_revision_without_business_or_model_writes(tmp_path, source_bundle):
    password = 'synthetic-quality-export-password'
    store = AccessStore('sqlite:///' + str(tmp_path/'auth.sqlite'), test=True)
    store.initialize()
    store.create_user('developer', password, '합성', 'developer')
    class CountingModel(FakeLocalModel):
        calls = 0
        async def generate(self, **kwargs):
            self.calls += 1
            return await super().generate(**kwargs)
    provider = CountingModel()
    db = Database.for_test(tmp_path/'business.sqlite')
    app = create_app(database=db, api_key=KEY, access_store=store, enforce_user_auth=True, draft_provider=provider)
    with TestClient(app, headers={'X-Project-Key': KEY}) as client:
        ingest(db, source_bundle)
        token = client.post('/api/v1/auth/login', json={'username': 'developer', 'password': password}).json()['access_token']
        headers = {'Authorization': 'Bearer ' + token}
        site = client.post('/api/v1/sites', json={'name': '가상'}, headers=headers).json()
        chunk = client.get('/api/v1/hazards', headers=headers).json()['items'][0]['chunk_id']
        run = client.post('/api/v1/drafts', json={'work_text': '가상 작업', 'chunk_ids': [chunk]}, headers=headers).json()
        body = {'site_id': site['site_id'], 'title': '가상', 'document_state': 'saved',
            'tasks': [{'name': '가상', 'risk_items': [{'hazard': '수정한 위험', 'origin_run_id': run['run_id']}]}]}
        saved = client.post('/api/v1/assessments', json=body, headers={**headers, 'Idempotency-Key': 'quality-export-fixture'}).json()
        updated = client.put('/api/v1/assessments/' + saved['assessment_id'],
            json={**body, 'title': '나중에 변경한 제목', 'expected_version': saved['version']},
            headers={**headers, 'Idempotency-Key': 'quality-export-later'}).json()
        assert updated['version'] == saved['version'] + 1
        source = telemetry()
        source['attempts'][0]['result_links'] = [{'assessment_id': saved['assessment_id'], 'assessment_version': saved['version']}]
        before = client.get('/api/v1/assessments', headers=headers).json()
        from app import tables
        def business_counts():
            with db.session() as connection:
                return {table.name: connection.execute(select(func.count()).select_from(table)).scalar()
                    for table in tables.metadata.sorted_tables}
        counts, calls = business_counts(), provider.calls
        packet = collect_quality(client, {'username': 'developer', 'password': password}, source)
        assert packet['original_runs'][run['run_id']]['items'][0]['hazard'] == run['data']['candidates'][0]['hazard']
        assert packet['attempts'][0]['references'][0]['revision'] == saved
        assert client.get('/api/v1/assessments', headers=headers).json() == before
        assert client.get('/api/v1/drafts/' + run['run_id'], headers=headers).json()['data'] == run['data']
        assert business_counts() == counts and provider.calls == calls
    store.engine.dispose()
    db.close()
