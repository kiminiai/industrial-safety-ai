"""Real app/storage integration with synthetic references, no live model."""
from copy import deepcopy
import asyncio
import threading
import pytest
from app.generation import DraftService
from app.models import DraftRequest
from app.errors import DomainError
from test_integrations import FakeLocalModel
from test_tbm_preparations import env, post
from app.tbm_models import PreparationUpdate
from app.migration import backup_snapshot, restore_snapshot
from app.db import Database
from app import tbm_schema
from app.tbm_repository import TBMRepository

def created(env):
    c, db, repo, p = env
    d = post(c, p).json()
    return c, d

def generate(c, d, key='education-generate-0001'):
    return c.post(f"/api/v1/tbm/preparations/{d['tbm_id']}/education",
        json={'expected_version':d['version']}, headers={'Idempotency-Key':key})

def test_generate_persist_replay_and_original_history(env):
    c, d = created(env)
    before = deepcopy(d)
    response = generate(c, d)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['version'] == 2 and result['model_generated'] is False
    education = result['education']
    assert education['mode'] == 'extractive_template'
    assert education['meeting_status'] == 'not_recorded'
    assert education['sections'][0]['text'] == d['input']['work_text']
    assert education['sections'][1]['text'].startswith('미입력')
    assert result['input']['weather'] is None
    assert generate(c, d).json() == result
    assert c.get(f"/api/v1/tbm/preparations/{d['tbm_id']}").json() == result
    assert c.get(f"/api/v1/tbm/preparations/{d['tbm_id']}/revisions/1").json() == before

def test_manual_edit_citations_context_and_conflict(env):
    c, d = created(env)
    d = generate(c, d).json()
    edit = {'expected_version':2, 'context_sha256':d['education']['context_sha256'],
            'sections':deepcopy(d['education']['sections'])}
    edit['sections'][0]['text'] = '진행자가 확인·수정한 안내'
    url = f"/api/v1/tbm/preparations/{d['tbm_id']}/education"
    headers = {'Idempotency-Key':'education-edit-0001'}
    r = c.put(url, json=edit, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()['version'] == 3 and r.json()['education']['mode'] == 'user_edited'
    assert c.put(url, json=edit, headers=headers).json() == r.json()
    assert c.put(url, json=edit, headers={'Idempotency-Key':'education-edit-stale'}).status_code == 409

@pytest.mark.parametrize('change', ['citation','context','meeting','blank'])
def test_invalid_edits_never_persist(env, change):
    c, d = created(env)
    d = generate(c, d).json()
    edit = {'expected_version':2, 'context_sha256':d['education']['context_sha256'],
            'sections':deepcopy(d['education']['sections'])}
    if change == 'citation':
        edit['sections'][-2]['reference_ids'] = ['invented-reference']
    elif change == 'context': edit['context_sha256'] = '0'*64
    elif change == 'meeting': edit['meeting_status'] = 'completed'
    else: edit['sections'][0]['text'] = '  '
    r = c.put(f"/api/v1/tbm/preparations/{d['tbm_id']}/education",json=edit,
        headers={'Idempotency-Key':'invalid-edit-0001'})
    assert r.status_code in (409,422)
    assert c.get(f"/api/v1/tbm/preparations/{d['tbm_id']}").json() == d

def test_fact_update_clears_outdated_education(env):
    c, d = created(env)
    d = generate(c,d).json()
    payload = {**d['input'], 'expected_version':2, 'weather':'사용자가 입력한 비'}
    r = c.put(f"/api/v1/tbm/preparations/{d['tbm_id']}", json=payload,
        headers={'Idempotency-Key':'facts-update-0001'})
    assert r.status_code == 200 and r.json()['education'] is None
    assert r.json()['input']['weather'] == payload['weather']

def test_education_requires_auth_and_feature(env):
    c, d = created(env)
    url=f"/api/v1/tbm/preparations/{d['tbm_id']}/education"
    assert c.post(url,json={'expected_version':1},headers={'X-Project-Key':'invalid'}).status_code==401
    caps=c.get('/api/v1/capabilities').json()['tbm_preparation']
    assert caps['education_template'] and not caps['llm_generation'] and not caps['pptx']

def test_edited_text_cannot_claim_server_template(env):
    c, d = created(env)
    d=generate(c,d).json()
    education=deepcopy(d['education'])
    education['sections'][0]['text']='임의로 바꾼 문장'
    payload={**d['input'],'expected_version':2,'education':education}
    r=c.put(f"/api/v1/tbm/preparations/{d['tbm_id']}",json=payload,
        headers={'Idempotency-Key':'forged-template-0001'})
    assert r.status_code==422 and r.json()['error']['code']=='TBM_TEMPLATE_CONTENT_CHANGED'

def test_education_backup_restore_and_history(env,tmp_path):
    c,d=created(env)
    d=generate(c,d).json()
    backup=backup_snapshot(env[1])
    db=Database.for_test(tmp_path/'restored.sqlite3')
    try:
        db.initialize()
        tbm_schema.initialize(db)
        restore_snapshot(db,backup)
        assert TBMRepository(db).get(d['tbm_id'])==d
        assert TBMRepository(db).get(d['tbm_id'],1)['education'] is None
    finally: db.close()

def test_disabled_education_route(client,monkeypatch):
    # Core fixture leaves the optional TBM feature OFF.
    r=client.post('/api/v1/tbm/preparations/missing/education',json={'expected_version':1},
        headers={'Idempotency-Key':'disabled-education-0001'})
    assert r.status_code==503 and r.json()['error']['code']=='TBM_PREPARATION_DISABLED'

def test_cancel_during_db_begin_has_no_orphan_run(client, monkeypatch):
    repo=client.app.state.repository
    request=DraftRequest(work_text='합성 작업',chunk_ids=[repo.catalog()['items'][0]['chunk_id']])
    service=DraftService(repo,FakeLocalModel())
    committed=threading.Event()
    release=threading.Event()
    original=service._begin
    def delayed(*args):
        result=original(*args)
        committed.set()
        assert release.wait(5)
        return result
    monkeypatch.setattr(service,'_begin',delayed)
    async def run():
        task=asyncio.create_task(service.generate(request,'cancel-during-commit'))
        try:
            for _ in range(1000):
                if committed.is_set(): break
                await asyncio.sleep(.005)
            assert committed.is_set()
            task.cancel()
        finally: release.set()
        with pytest.raises(asyncio.CancelledError): await task
        with pytest.raises(DomainError) as exc:
            await service.generate(request,'cancel-during-commit')
        assert exc.value.code=='PREVIOUS_DRAFT_FAILED'
    asyncio.run(run())
    with repo.db.session() as db:
        rows=db.execute('SELECT status,error_code FROM ai_runs').fetchall()
    assert len(rows)==1 and rows[0]['status']=='failed' and rows[0]['error_code']=='CANCELLED'
