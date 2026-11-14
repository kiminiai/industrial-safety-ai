import asyncio
import hashlib
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.main import create_app
from app.migration import backup_snapshot
from app.errors import DomainError

PATH = '/api/v1/work-input/preview'
KEY = 'synthetic-work-input-key-' + 'x' * 32


class Model:
    name = 'synthetic-input-NOT-LLM'
    local_only = True
    output = '{"proposals":[]}'
    calls = 0

    async def json_chat(self, system, context, schema):
        self.calls += 1
        self.context = context
        self.schema = schema
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('WORK_INPUT_ASSISTANT_ENABLED', '1')
    monkeypatch.delenv('WORK_INPUT_MODEL', raising=False)
    model = Model()
    db = Database.for_test(tmp_path / 'work.db')
    with TestClient(create_app(database=db, api_key=KEY, draft_provider=model),
                    headers={'X-Project-Key': KEY}) as client:
        yield SimpleNamespace(client=client, model=model, db=db)
    db.close()


def test_verbatim_preview_replacement_confirmation_and_no_writes(setup):
    s = setup
    body = {'message': '현장명: 합성 창고\n작업조건: 통로가 좁습니다.', 'filled_fields': ['site_name', 'task_name']}
    s.model.output = json.dumps({'proposals': [{'field': 'site_name', 'quote': '합성 창고'},
                                              {'field': 'task_conditions', 'quote': '통로가 좁습니다.'}]})
    before = backup_snapshot(s.db)
    r = s.client.post(PATH, json=body)
    assert r.status_code == 200
    result = r.json()
    assert r.headers['cache-control'] == 'no-store'
    assert result['proposals'] == [
        {'field': 'site_name', 'label': '현장명', 'text': '합성 창고', 'action': 'replace', 'requires_confirmation': True},
        {'field': 'task_conditions', 'label': '작업조건', 'text': '통로가 좁습니다.', 'action': 'set', 'requires_confirmation': True}]
    assert [q['field'] for q in result['questions']] == ['task_description']
    assert not result['saved'] and not result['search_performed'] and not result['facts_verified']
    assert not result['safety_assessed']
    assert result['request_sha256'] == hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()
    assert s.model.context['message'] == body['message']
    assert backup_snapshot(s.db) == before
    assert s.client.get('/api/v1/capabilities').json()['work_input']['enabled'] is True


@pytest.mark.parametrize('output', [
    'not JSON', '{"proposals":null}', '{"proposals":[{"field":"task_name","quote":"invented"}]}',
    '{"proposals":[{"field":"site_id","quote":"대차"}]}',
    '{"proposals":[{"field":"task_name","quote":"대차"},{"field":"task_name","quote":"운반"}]}',
    '{"proposals":[{"field":"task_name","quote":" "}]}',
    '{"proposals":[{"field":"task_name","quote":"대차","saved":true}]}',
    '{"proposals":[{"field":"task_name","quote":"대차"},{"field":"task_conditions","quote":"invented"}]}',
])
def test_invalid_model_result_fails_whole_preview_without_partial_result(setup, output):
    setup.model.output = output
    before = backup_snapshot(setup.db)
    r = setup.client.post(PATH, json={'message': '대차 운반'})
    assert r.status_code == 502 and r.json()['error']['code'] == 'INVALID_MODEL_OUTPUT'
    assert 'proposals' not in r.json() and 'invented' not in r.text
    assert backup_snapshot(setup.db) == before


@pytest.mark.parametrize('body', [
    {'message': '  '}, {'message': 'a\x00b'}, {'message': 'x' * 6001},
    {'message': '운반', 'filled_fields': ['task_name', 'task_name']},
    {'message': '운반', 'filled_fields': ['site_id']}, {'message': '운반', 'save': True},
])
def test_invalid_input_never_calls_model(setup, body):
    assert setup.client.post(PATH, json=body).status_code == 422
    assert setup.model.calls == 0


def test_invalid_unicode_is_rejected(setup):
    r = setup.client.post(PATH, content=b'{"message":"\\ud800"}', headers={'Content-Type': 'application/json'})
    assert r.status_code == 422 and setup.model.calls == 0


def test_field_limits_are_not_silently_truncated(setup):
    setup.model.output = json.dumps({'proposals': [{'field': 'site_name', 'quote': '가' * 301}]})
    assert setup.client.post(PATH, json={'message': '가' * 301}).status_code == 502


def test_empty_proposal_and_original_spacing(setup):
    body = {'message': '  아직 모릅니다.\n', 'filled_fields': ['site_name']}
    r = setup.client.post(PATH, json=body)
    assert r.status_code == 200 and r.json()['proposals'] == []
    assert [q['field'] for q in r.json()['questions']] == ['task_name', 'task_description']
    assert setup.model.context['message'] == body['message']


def test_auth_required_and_provider_error_preserved(setup):
    assert setup.client.post(PATH, json={'message': '대차'}, headers={'X-Project-Key': 'wrong'}).status_code == 401
    assert setup.model.calls == 0
    setup.model.output = DomainError('MODEL_HTTP_ERROR', '연결 확인', 502)
    assert setup.client.post(PATH, json={'message': '대차'}).json()['error']['code'] == 'MODEL_HTTP_ERROR'


@pytest.mark.parametrize('mode,expected', [('disabled',503), ('remote',503), ('busy',429), ('timeout',504)])
def test_provider_guards_and_shared_lock(tmp_path, monkeypatch, mode, expected):
    import app.main as main
    from app.generation import DraftService
    monkeypatch.delenv('WORK_INPUT_MODEL', raising=False)
    monkeypatch.setenv('WORK_INPUT_ASSISTANT_ENABLED', '0' if mode == 'disabled' else '1')
    model = Model()
    if mode == 'remote': model.local_only = False
    if mode == 'timeout':
        async def slow(*args): await asyncio.sleep(1)
        model.json_chat = slow
    if mode == 'busy':
        def locked(*args):
            service = DraftService(*args)
            service.semaphore = asyncio.Semaphore(0)
            return service
        monkeypatch.setattr(main, 'DraftService', locked)
    db = Database.for_test(tmp_path / 'guard.db')
    try:
        with TestClient(create_app(database=db, api_key=KEY, draft_provider=model, model_timeout_seconds=.01),
                        headers={'X-Project-Key': KEY}) as client:
            assert client.post(PATH, json={'message': '대차'}).status_code == expected
            if mode in ('disabled', 'remote'): assert client.get('/api/v1/capabilities').json()['work_input']['enabled'] is False
    finally: db.close()


def test_separate_input_model_does_not_replace_risk_or_tbm_provider(tmp_path, monkeypatch):
    import app.main as main
    monkeypatch.setenv('WORK_INPUT_ASSISTANT_ENABLED', '1')
    monkeypatch.setenv('WORK_INPUT_MODEL', 'input-model')
    monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED', '0')
    input_model = Model()
    monkeypatch.setattr(main, 'local_model_from_env', lambda **kw: input_model if kw == {'model_override': 'input-model'} else None)
    draft_model = Model()
    db = Database.for_test(tmp_path / 'provider.db')
    try:
        with TestClient(create_app(database=db, api_key=KEY, draft_provider=draft_model), headers={'X-Project-Key': KEY}) as client:
            assert client.post(PATH, json={'message': '모름'}).status_code == 200
            assert input_model.calls == 1 and draft_model.calls == 0
    finally: db.close()
