"""LLM proposal contract and persistence; synthetic model output, real API/store code."""
from copy import deepcopy
import io
import json
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from app.main import create_app
from app.errors import DomainError
from app.migration import backup_snapshot, restore_snapshot
from app.db import Database
from app import tbm_schema
from app.tbm_models import PreparationUpdate
from scripts.check_tbm_download import checked_pages
from test_tbm_preparations import env, KEY, post


class Provider:
    local_only = True
    name = 'local:synthetic-contract-model'

    def __init__(self):
        self.calls = []
        self.output = None
        self.on_call = None

    async def json_chat(self, system, payload, schema):
        self.calls.append((system, deepcopy(payload), deepcopy(schema)))
        if self.on_call: self.on_call()
        if isinstance(self.output, Exception): raise self.output
        if self.output is not None: return self.output
        refs = [ref['reference_id'] for ref in payload['selected_references']]
        return json.dumps({'sections': [
            {'title': '작업 안내 제안', 'text': '입력된 작업 순서를 함께 확인해 주세요.', 'reference_ids': []},
            {'title': '참고자료 검토 질문', 'text': '선택한 위험요인이 실제 작업에 해당하는지 확인해 주세요.', 'reference_ids': refs}
        ]}, ensure_ascii=False)


@pytest.fixture
def generated(env, monkeypatch):
    _, db, _, payload = env
    monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED', '1')
    monkeypatch.setenv('TBM_PPTX_EXPORT_ENABLED', '1')
    provider = Provider()
    app = create_app(database=db, api_key=KEY, draft_provider=provider)
    with TestClient(app, headers={'X-Project-Key': KEY}) as client:
        document = post(client, payload).json()
        yield client, db, document, provider


def preview(client, document, **overrides):
    return client.post(f"/api/v1/tbm/preparations/{document['tbm_id']}/education/generate-preview",
        json={'expected_version': document['version'], 'instruction': '처음 작업하는 사람을 위한 짧은 두 항목으로 구성해 주세요.', **overrides})


def save(client, document, proposal, key='reviewed-ai-proposal'):
    return client.put(f"/api/v1/tbm/preparations/{document['tbm_id']}/education",
        json={name: proposal[name] for name in ('expected_version', 'context_sha256', 'sections')},
        headers={'Idempotency-Key': key})


def test_preview_is_read_only_and_reviewed_save_keeps_input_history_ai_labels_and_pptx(generated, tmp_path):
    client, db, document, model = generated
    before = backup_snapshot(db)
    response = preview(client, document)
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert response.headers['cache-control'] == 'no-store'
    assert proposal['saved'] is False and proposal['model_generated'] is True
    assert not proposal['facts_verified'] and not proposal['safety_assessed'] and not proposal['meeting_recorded']
    assert {'weather', 'changes'} <= set(proposal['unknown_fields'])
    assert backup_snapshot(db) == before
    assert model.calls[0][1]['saved_input'] == document['input']
    assert model.calls[0][1]['selected_references'] == document['references']
    assert all(section['kind'] == 'ai_proposal' for section in proposal['sections'])
    saved = save(client, document, proposal)
    assert saved.status_code == 200, saved.text
    value = saved.json()
    assert value['version'] == 2 and value['input'] == document['input']
    assert value['model_generated'] and value['education']['model_generated']
    assert value['education']['format_version'] == 'tbm-education-v2'
    assert value['education']['mode'] == 'user_edited'
    assert value['meeting_status'] == 'not_recorded' and value['attendance_recorded'] is False
    assert save(client, document, proposal).json() == value
    assert len(model.calls) == 1
    assert client.get(f"/api/v1/tbm/preparations/{document['tbm_id']}/revisions/1").json() == document
    output = client.get(f"/api/v1/tbm/preparations/{document['tbm_id']}/education.pptx", params={'version': 2})
    assert output.status_code == 200
    file = tmp_path / 'ai-proposal.pptx'
    file.write_bytes(output.content)
    assert checked_pages(file, value) == 2
    deck = Presentation(io.BytesIO(output.content))
    assert all('AI 생성 제안' in slide.shapes[1].text for slide in deck.slides)
    assert all('LLM 생성: 포함' in slide.notes_slide.notes_text_frame.text for slide in deck.slides)
    target = Database.for_test(tmp_path / 'restored.sqlite')
    try:
        target.initialize()
        tbm_schema.initialize(target)
        restored = restore_snapshot(target, backup_snapshot(db))
        assert restored['mode'] == 'copied_and_verified'
        assert backup_snapshot(target) == backup_snapshot(db)
    finally: target.close()


@pytest.mark.parametrize('case', ['bad_json', 'empty', 'unknown_reference', 'duplicate_reference', 'control', 'extra', 'missing_refs'])
def test_bad_model_output_never_persists(generated, case):
    client, db, document, model = generated
    row = {'title': '합성', 'text': '합성 생성안', 'reference_ids': []}
    data = {'sections': [row]}
    if case == 'empty': data['sections'] = []
    elif case == 'unknown_reference': row['reference_ids'] = ['not-selected']
    elif case == 'duplicate_reference': row['reference_ids'] = [document['references'][0]['reference_id']] * 2
    elif case == 'control': row['text'] = 'bad\x00'
    elif case == 'extra': data['weather'] = 'invented'
    elif case == 'missing_refs': row.pop('reference_ids')
    model.output = 'not JSON' if case == 'bad_json' else json.dumps(data)
    before = backup_snapshot(db)
    response = preview(client, document)
    assert response.status_code == (422 if case == 'empty' else 502)
    assert backup_snapshot(db) == before


@pytest.mark.parametrize('extra', [{'expected_version': 0}, {'expected_version': True}, {'instruction': '  '}, {'instruction': 'x' * 1001}])
def test_invalid_requests_do_not_call_model(generated, extra):
    client, db, document, model = generated
    before = backup_snapshot(db)
    assert preview(client, document, **extra).status_code == 422
    assert model.calls == [] and backup_snapshot(db) == before


def test_stale_version_before_and_during_generation(generated):
    client, db, document, model = generated
    assert preview(client, document, expected_version=2).status_code == 409
    assert model.calls == []
    def update():
        client.app.state.tbm_repository.save(PreparationUpdate(**{**document['input'], 'title': '동시 수정'}, expected_version=1),
                                             'concurrent-input-change', document['tbm_id'])
    model.on_call = update
    assert preview(client, document).status_code == 409
    current = client.get(f"/api/v1/tbm/preparations/{document['tbm_id']}").json()
    assert current['version'] == 2 and current['education'] is None


def test_provider_failure_releases_model_slot_and_leaves_no_saved_result(generated):
    client, db, document, model = generated
    before = backup_snapshot(db)
    model.output = DomainError('MODEL_TIMEOUT', '모델 시간 초과', 504)
    assert preview(client, document).status_code == 504
    assert backup_snapshot(db) == before
    model.output = None
    assert preview(client, document).status_code == 200


def test_unconfigured_disabled_and_remote_provider_are_not_called(env, monkeypatch):
    _, db, _, payload = env
    for enabled, provider in [(False, Provider()), (True, None), (True, Provider())]:
        if enabled and provider: provider.local_only = False
        monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED', '1' if enabled else '0')
        with TestClient(create_app(database=db, api_key=KEY, draft_provider=provider), headers={'X-Project-Key': KEY}) as client:
            document = post(client, payload).json()
            assert not client.get('/api/v1/capabilities').json()['tbm_preparation']['llm_generation']
            assert preview(client, document).status_code == 503
            if provider: assert not provider.calls


def test_large_context_is_rejected_without_truncation_or_model_call(generated):
    client, db, document, model = generated
    payload = {**document['input'], 'work_text': '가' * 7000, 'company_rules': '나' * 5000}
    large = post(client, payload, key='large-context-input').json()
    before = backup_snapshot(db)
    response = preview(client, large)
    assert response.status_code == 422 and response.json()['error']['code'] == 'TBM_GENERATION_CONTEXT_TOO_LARGE'
    assert not model.calls and backup_snapshot(db) == before


def test_missing_reference_can_use_user_input_but_cannot_invent_citations(generated):
    client, db, document, model = generated
    direct = post(client, {**document['input'], 'reference_chunk_ids': []}, key='no-reference-input').json()
    response = preview(client, direct)
    assert response.status_code == 200
    assert model.calls[-1][2]['$defs']['ProposalSection']['properties']['reference_ids']['maxItems'] == 0
    assert all(not section['reference_ids'] for section in response.json()['sections'])


def test_review_save_rechecks_context_and_version(generated):
    client, db, document, model = generated
    proposal = preview(client, document).json()
    wrong = {**proposal, 'context_sha256': 'a' * 64}
    before = backup_snapshot(db)
    assert save(client, document, wrong).status_code == 409
    assert backup_snapshot(db) == before
    assert save(client, document, proposal).status_code == 200
    assert save(client, document, proposal, key='another-review-click').status_code == 409


def test_change_request_uses_saved_education_without_replacing_it(generated):
    client, db, document, model = generated
    proposal = preview(client, document).json()
    saved = save(client, document, proposal).json()
    before = backup_snapshot(db)
    change = preview(client, saved, instruction='첫 번째 항목을 짧은 질문으로 바꿔 주세요.')
    assert change.status_code == 200
    assert model.calls[-1][1]['current_education'] == saved['education']
    assert model.calls[-1][1]['saved_input'] == document['input']
    assert backup_snapshot(db) == before


def test_dedicated_tbm_model_keeps_legacy_provider_separate(env, monkeypatch):
    import app.main as main_module
    _, db, _, payload = env
    legacy, dedicated = Provider(), Provider()
    dedicated.name = 'local:dedicated-tbm-contract-model'
    monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED', '1')
    monkeypatch.setenv('TBM_LLM_MODEL', 'dedicated-tbm-contract-model')
    def factory(*, model_override):
        assert model_override == 'dedicated-tbm-contract-model'
        return dedicated
    monkeypatch.setattr(main_module, 'local_model_from_env', factory)
    with TestClient(create_app(database=db, api_key=KEY, draft_provider=legacy), headers={'X-Project-Key': KEY}) as client:
        document = post(client, payload).json()
        assert client.get('/api/v1/capabilities').json()['tbm_preparation']['llm_generation_model'] == dedicated.name
        assert preview(client, document).status_code == 200
        assert not legacy.calls and len(dedicated.calls) == 1
