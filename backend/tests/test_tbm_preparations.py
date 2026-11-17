"""Full create_app integration with real repository code and synthetic references.

SQLite is an explicit offline test double. These are not MySQL/live model tests.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update, text, inspect, func
from app.db import Database
from app.main import create_app
from app.ingest import ingest
from app.models import SiteInput, AssessmentInput, AssessmentUpdate
from app.repository import Repository
from app.tbm_models import PreparationInput, PreparationUpdate, canonical
from app.tbm_repository import TBMRepository, sha
from app import tbm_schema as ts
from app import tables as core
from app.errors import DomainError
from app.migration import backup_snapshot, restore_snapshot, digest, table_rows
from app.public_sources import PublicSource, stage_public_source
from app.public_corpus import PublicHandoff, PublicExcerpt, ingest_public

KEY = 'synthetic-tbm-api-test-key-at-least-32-characters'


@pytest.fixture
def env(tmp_path, monkeypatch, source_bundle):
    monkeypatch.setenv('TBM_PREPARATION_ENABLED', '1')
    monkeypatch.setenv('SEARCH_BACKEND', 'disabled')
    monkeypatch.delenv('LOCAL_LLM_BASE_URL', raising=False)
    db = Database.for_test(tmp_path / 'tbm.sqlite3')
    db.initialize()
    ts.initialize(db)
    ingest(db, source_bundle)
    repo = Repository(db)
    site = repo.create_site(SiteInput(name='가상 물류창고', location='테스트 위치'))
    chunk = repo.catalog()['items'][0]['chunk_id']
    payload = {'site_id': site['site_id'], 'title': '입고 정리 교육자료 준비',
               'work_date': '2026-11-17', 'work_text': '  상자를 선반으로 이동한다.\n실내 작업 🙂 ',
               'weather': None, 'changes': '', 'reference_chunk_ids': [chunk]}
    app = create_app(database=db, api_key=KEY)
    with TestClient(app, headers={'X-Project-Key': KEY}) as client:
        yield client, db, repo, payload
    db.close()


def post(c, p, key='tbm-request-0001'):
    return c.post('/api/v1/tbm/preparations', json=p, headers={'Idempotency-Key': key})


def count(db, table):
    with db.session() as s:
        return s.execute(select(func.count()).select_from(table)).scalar()


def assessment(repo, p, state='saved'):
    return repo.save(AssessmentInput(site_id=p['site_id'], title='가상 평가표', document_state=state,
        tasks=[{'name': '가상작업', 'description': '', 'conditions': '',
                'risk_items': [{'hazard': '가상위험', 'current_measures': None}]}]), 'assessment-request-0001')


def public_reference(db, root, usage='common'):
    path = root / (usage + '.txt')
    path.write_text('가상 사고사례 본문\n원문 공백 유지 ', encoding='utf-8')
    source = PublicSource(source_id='synthetic-' + usage, title='합성 교육참고', publisher='테스트',
        source_url='https://example.org/cases/' + usage, usage=usage, content_kind='accident_case',
        logistics_applicability='applicable', reuse_review='allowed', reuse_basis='합성 시험자료')
    result = stage_public_source(source, path, root / 'archive')
    h = PublicHandoff(source=source, raw_sha256=result['raw_sha256'], extraction_version='synthetic-v1',
        reviewed_by='synthetic-reviewer', excerpts=[PublicExcerpt(excerpt_id='example-1', locator='가상 1쪽',
        text=path.read_text(encoding='utf-8'), work_tags=['합성'])])
    return ingest_public(db, h, root / 'archive')['chunk_ids'][0]


def test_create_read_and_preserve_user_facts(env):
    c, db, repo, p = env
    before = repo.summary()
    r = post(c, p)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d['input']['work_text'] == p['work_text']
    assert d['input']['weather'] is None and d['input']['changes'] == ''
    assert d['document_state'] == 'draft' and d['meeting_status'] == 'not_recorded'
    assert d['model_generated'] is False and d['attendance_recorded'] is False
    assert d['references'][0]['kind'] == 'enterprise_reference'
    assert c.get('/api/v1/tbm/preparations/' + d['tbm_id']).json() == d
    assert repo.summary() == before
    assert r.headers['cache-control'] == 'no-store'
    assert count(db, ts.preparations) == count(db, ts.revisions) == count(db, ts.requests) == 1


def test_no_source_draft_warns_without_inventing(env):
    c, db, repo, p = env
    p['reference_chunk_ids'] = []
    d = post(c, p).json()
    assert d['references'] == [] and len(d['warnings']) == 2
    assert d['input']['company_rules'] is None


def test_idempotent_create_and_conflict(env):
    c, db, repo, p = env
    a = post(c, p).json()
    assert post(c, p).json() == a
    assert post(c, {**p, 'title': '변경'}).status_code == 409
    assert count(db, ts.preparations) == 1


def test_updates_and_replay_return_the_original_revision(env):
    c, db, repo, p = env
    a = post(c, p).json(); url = '/api/v1/tbm/preparations/' + a['tbm_id']
    p2 = {**p, 'changes': '오늘 동선 변경', 'expected_version': 1}
    r = c.put(url, json=p2, headers={'Idempotency-Key': 'update-request-0001'})
    assert r.status_code == 200, r.text
    second = r.json(); assert second['version'] == 2
    assert c.put(url, json=p2, headers={'Idempotency-Key': 'update-request-0002'}).status_code == 409
    third = c.put(url, json={**p2, 'expected_version': 2, 'weather': '사용자가 확인한 비'},
                  headers={'Idempotency-Key': 'update-request-0003'}).json()
    assert third['version'] == 3
    assert c.put(url, json=p2, headers={'Idempotency-Key': 'update-request-0001'}).json() == second
    assert c.get(url + '/revisions/1').json() == a
    assert [r['version'] for r in c.get(url + '/revisions').json()['items']] == [1, 2, 3]
    assert count(db, ts.preparations) == 1


def test_assessment_version_is_pinned_and_newer_version_is_only_reported(env):
    c, db, repo, p = env
    a = assessment(repo, p)
    p['assessment_reference'] = {'assessment_id': a['assessment_id'], 'version': 1}
    first = post(c, p).json(); url = '/api/v1/tbm/preparations/' + first['tbm_id']
    edit = AssessmentUpdate(site_id=p['site_id'], title='수정된 평가표', document_state='saved',
        expected_version=1, tasks=[{'name': '가상작업2', 'description': '', 'conditions': '',
                                   'risk_items': [{'hazard': '새 가상위험'}]}])
    repo.save(edit, 'assessment-update-0001', a['assessment_id'])
    assert c.get(url).json() == first
    status = c.get(url + '/reference-status').json()
    assert status['assessment_reference']['newer_version_available'] is True
    assert status['content_changed'] is False
    assert c.get(url + '/revisions/1').json()['references'][0]['data'] == a


@pytest.mark.parametrize('mode', ['missing', 'draft', 'other_site'])
def test_bad_assessment_reference_rolls_back(env, mode):
    c, db, repo, p = env
    a = assessment(repo, p, 'draft' if mode == 'draft' else 'saved')
    p['assessment_reference'] = {'assessment_id': a['assessment_id'], 'version': 9 if mode == 'missing' else 1}
    if mode == 'other_site':
        p['site_id'] = repo.create_site(SiteInput(name='다른 현장'))['site_id']
    assert post(c, p).status_code == 422
    assert count(db, ts.preparations) == count(db, ts.requests) == 0


@pytest.mark.parametrize('usage,expected', [('common', 201), ('tbm', 201), ('risk_assessment', 422)])
def test_public_purpose_selection(env, tmp_path, usage, expected):
    c, db, repo, p = env
    cid = public_reference(db, tmp_path, usage)
    p['reference_chunk_ids'] = [cid]
    r = post(c, p)
    assert r.status_code == expected, r.text
    if expected == 201:
        e = r.json()['references'][0]
        assert e['kind'] == 'public_reference' and e['data']['usage'] == usage
        assert e['data']['text'].endswith(' ')
        assert e['sha256'] == sha(canonical(e['data']))
    else:
        assert count(db, ts.requests) == 0


def test_unknown_source_and_site_are_not_silently_dropped(env):
    c, db, repo, p = env
    assert post(c, {**p, 'reference_chunk_ids': ['missing']}).status_code == 422
    assert post(c, {**p, 'site_id': 'missing'}).status_code == 422
    assert count(db, ts.preparations) == 0
    assert post(c, p).status_code == 201  # Earlier rejected key left no partial write.


def test_source_tamper_blocks_save(env):
    c, db, repo, p = env
    with db.session(write=True) as s:
        s.execute(update(core.source_records).values(content_sha256='0' * 64))
    assert post(c, p).status_code == 503
    assert count(db, ts.preparations) == 0


@pytest.mark.parametrize('table', [ts.preparations, ts.revisions])
def test_snapshot_tamper_is_not_returned(env, table):
    c, db, repo, p = env
    d = post(c, p).json()
    with db.session(write=True) as s:
        s.execute(update(table).values(snapshot_sha256='0' * 64))
    suffix = '/revisions/1' if table is ts.revisions else ''
    assert c.get('/api/v1/tbm/preparations/' + d['tbm_id'] + suffix).status_code == 503


def test_site_cannot_be_silently_changed(env):
    c, db, repo, p = env
    d = post(c, p).json()
    p['site_id'] = repo.create_site(SiteInput(name='다른 현장'))['site_id']
    r = c.put('/api/v1/tbm/preparations/' + d['tbm_id'], json={**p, 'expected_version': 1},
              headers={'Idempotency-Key': 'change-site-0001'})
    assert r.status_code == 422
    assert count(db, ts.revisions) == 1


@pytest.mark.parametrize('key', [None, '', 'short', 'bad key 123', '한글키12345678', 'x' * 101])
def test_invalid_request_keys(env, key):
    c, db, repo, p = env
    if key is not None and not key.isascii():
        with pytest.raises(DomainError):
            TBMRepository(db).save(PreparationInput(**p), key)
        return
    headers = {} if key is None else {'Idempotency-Key': key}
    assert c.post('/api/v1/tbm/preparations', json=p, headers=headers).status_code == 422


@pytest.mark.parametrize('field,value', [
    ('title', ''), ('title', '  '), ('title', '가' * 301), ('title', 33),
    ('work_text', ''), ('work_text', 'x' * 7001), ('work_text', '\x00'),
    ('work_date', '2026-02-30'), ('work_date', '2026-2-03'), ('work_date', 20261117),
    ('weather', 'x' * 1001), ('weather', '\x01'), ('site_id', ' padded'),
    ('reference_chunk_ids', ['same', 'same']), ('reference_chunk_ids', ['x'] * 21),
    ('assessment_reference', {'assessment_id': 'abc', 'version': True}),
    ('assessment_reference', {'assessment_id': 'abc', 'version': 1.2}),
    ('meeting_conducted', True), ('attendance', ['name']), ('source_text', 'forged'),
])
def test_invalid_payloads(env, field, value):
    c, db, repo, p = env
    r = post(c, {**p, field: value})
    assert r.status_code == 422, r.text
    assert count(db, ts.preparations) == 0


@pytest.mark.parametrize('field', ['title', 'weather', 'work_text', 'changes'])
def test_invalid_surrogate_is_422_not_500(env, field):
    c, db, repo, p = env
    r = c.post('/api/v1/tbm/preparations', content=json.dumps({**p, field: '\ud800'}),
               headers={'Content-Type': 'application/json', 'Idempotency-Key': 'unicode-test-0001'})
    assert r.status_code == 422
    assert '\\ud800' not in r.text


@pytest.mark.parametrize('suffix', ['', '/missing', '/missing/revisions', '/missing/revisions/1', '/missing/reference-status'])
def test_all_reads_require_project_key(env, suffix):
    c, db, repo, p = env
    assert c.get('/api/v1/tbm/preparations' + suffix, headers={'X-Project-Key': ''}).status_code == 401


def test_write_auth_and_missing_revision(env):
    c, db, repo, p = env
    r = c.post('/api/v1/tbm/preparations', json=p, headers={'X-Project-Key': '', 'Idempotency-Key': 'auth-test-0001'})
    assert r.status_code == 401
    d = post(c, p).json()
    assert c.get('/api/v1/tbm/preparations/' + d['tbm_id'] + '/revisions/2').status_code == 404
    assert c.get('/api/v1/tbm/preparations/' + d['tbm_id'] + '/revisions/0').status_code == 422


def test_list_filters_and_pagination(env):
    c, db, repo, p = env
    a = post(c, p).json()
    post(c, {**p, 'work_date': '2026-11-18'}, 'second-list-0001')
    r = c.get('/api/v1/tbm/preparations', params={'date_from': '2026-11-17', 'date_to': '2026-11-17'}).json()
    assert r['total'] == 1 and r['items'][0]['tbm_id'] == a['tbm_id']
    assert 'snapshot_json' not in r['items'][0]
    r = c.get('/api/v1/tbm/preparations', params={'limit': 1, 'offset': 1}).json()
    assert r['total'] == 2 and len(r['items']) == 1
    assert c.get('/api/v1/tbm/preparations', params={'site_id': 'missing'}).json()['total'] == 0


@pytest.mark.parametrize('params', [{'limit': 0}, {'limit': 101}, {'offset': -1}, {'offset': 100001},
    {'date_from': '2026-02-30'}, {'date_from': '2026-12-01', 'date_to': '2026-01-01'}])
def test_invalid_list_queries(env, params):
    c, db, repo, p = env
    assert c.get('/api/v1/tbm/preparations', params=params).status_code == 422


def test_concurrent_create_same_key_offline(env):
    c, db, repo, p = env
    store = TBMRepository(db)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: store.save(PreparationInput(**p), 'same-concurrent-0001'), range(10)))
    assert all(r == results[0] for r in results)
    assert count(db, ts.preparations) == count(db, ts.revisions) == count(db, ts.requests) == 1


def test_concurrent_updates_offline(env):
    c, db, repo, p = env
    store = TBMRepository(db); d = post(c, p).json()
    def edit(i):
        try:
            return store.save(PreparationUpdate(**p, expected_version=1), f'edit-concurrent-{i:04}', d['tbm_id'])
        except DomainError as e:
            return e.code
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(edit, range(4)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert results.count('VERSION_CONFLICT') == 3
    assert count(db, ts.revisions) == 2


def test_schema_default_disabled_and_no_implicit_ddl(tmp_path, monkeypatch):
    monkeypatch.delenv('TBM_PREPARATION_ENABLED', raising=False)
    db = Database.for_test(tmp_path / 'plain.sqlite3')
    with TestClient(create_app(database=db, api_key=KEY), headers={'X-Project-Key': KEY}) as c:
        assert c.get('/api/v1/tbm/preparations').status_code == 503
        assert not c.get('/api/v1/capabilities').json()['tbm_preparation']['enabled']
        assert not ts.NAMES.intersection(inspect(db.engine).get_table_names())
    db.close()


def test_flag_requires_initialized_extension(tmp_path, monkeypatch):
    monkeypatch.setenv('TBM_PREPARATION_ENABLED', '1')
    db = Database.for_test(tmp_path / 'missing.sqlite3')
    with pytest.raises(RuntimeError, match='TBM'):
        with TestClient(create_app(database=db, api_key=KEY)):
            pass
    assert not ts.NAMES.intersection(inspect(db.engine).get_table_names())
    db.close()


def test_invalid_flag_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv('TBM_PREPARATION_ENABLED', 'yes')
    db = Database.for_test(tmp_path / 'flag.sqlite3')
    with pytest.raises(RuntimeError, match='TBM_PREPARATION_ENABLED'):
        create_app(database=db, api_key=KEY)
    db.close()


def test_schema_idempotent_and_readiness(env):
    c, db, repo, p = env
    before = backup_snapshot(db)
    ts.initialize(db); db.check_ready(deep=True)
    assert backup_snapshot(db) == before
    assert c.get('/ready').status_code == 200
    with db.engine.begin() as connection:
        connection.execute(ts.versions.delete())
    assert c.get('/ready').status_code == 503


def test_partial_schema_can_resume_but_app_rejects(tmp_path):
    db = Database.for_test(tmp_path / 'partial.sqlite3'); db.initialize()
    ts.preparations.create(db.engine)
    with pytest.raises(RuntimeError):
        db.check_ready(deep=True)
    ts.initialize(db); db.check_ready(deep=True)
    db.close()


def test_unexpected_or_incompatible_schema_not_blessed(tmp_path):
    db = Database.for_test(tmp_path / 'bad.sqlite3'); db.initialize()
    with db.engine.begin() as connection:
        connection.execute(text('CREATE TABLE tbm_preparations (wrong INTEGER PRIMARY KEY)'))
    with pytest.raises(RuntimeError):
        ts.initialize(db)
    assert 'tbm_preparation_revisions' not in inspect(db.engine).get_table_names()
    db.close()


def test_mysql_schema_sql_not_a_live_engine_claim():
    sql = ts.schema_sql()
    assert 'LONGTEXT' in sql and 'InnoDB' in sql and 'utf8mb4_0900_bin' in sql
    assert sql.count('CREATE TABLE') == 4
    assert 'DROP TABLE' not in sql and 'ALTER TABLE' not in sql


def test_backup_restore_includes_tbm_and_replays(env, tmp_path):
    c, db, repo, p = env
    a = assessment(repo, p)
    p['assessment_reference'] = {'assessment_id': a['assessment_id'], 'version': 1}
    p['reference_chunk_ids'].append(public_reference(db, tmp_path))
    first = post(c, p).json()
    p2 = {**p, 'expected_version': 1, 'weather': '사용자 확인: 비'}
    second = c.put('/api/v1/tbm/preparations/' + first['tbm_id'], json=p2,
                   headers={'Idempotency-Key': 'restore-update-0001'}).json()
    b = backup_snapshot(db)
    assert b['format'] == 'risk-backend-logical-v2-tbm-v1'
    other = Database.for_test(tmp_path / 'restored.sqlite3'); other.initialize(); ts.initialize(other)
    report = restore_snapshot(other, deepcopy(b))
    assert report['mode'] == 'copied_and_verified'
    store = TBMRepository(other)
    assert store.get(first['tbm_id']) == second
    assert store.get(first['tbm_id'], 1) == first
    assert store.save(PreparationInput(**p), 'tbm-request-0001') == first
    assert restore_snapshot(other, deepcopy(b))['mode'] == 'already_identical'
    assert backup_snapshot(other) == b
    other.close()


def test_tbm_restore_requires_extension(env, tmp_path):
    c, db, repo, p = env
    post(c, p)
    target = Database.for_test(tmp_path / 'no-extension.sqlite3'); target.initialize()
    with pytest.raises(Exception):
        restore_snapshot(target, backup_snapshot(db))
    assert count(target, core.sites) == 0
    target.close()


def test_backup_tamper_rejected_before_writes(env, tmp_path):
    c, db, repo, p = env
    post(c, p)
    b = backup_snapshot(db)
    b['tables']['tbm_preparations'][0]['snapshot_sha256'] = '0' * 64
    b['hashes']['tbm_preparations'] = digest(b['tables']['tbm_preparations'])
    target = Database.for_test(tmp_path / 'tamper-target.sqlite3'); target.initialize(); ts.initialize(target)
    with pytest.raises(ValueError, match='TBM backup'):
        restore_snapshot(target, b)
    assert count(target, core.sites) == count(target, ts.preparations) == 0
    target.close()


def test_openapi_documents_preparation_and_preview_operations(env):
    c, db, repo, p = env
    paths = c.get('/openapi.json').json()['paths']
    relevant = {k: v for k, v in paths.items() if k.startswith('/api/v1/tbm/preparations')}
    preview = '/api/v1/tbm/preparations/{tbm_id}/education/adapt-preview'
    assert set(relevant[preview]) == {'post'}
    assert set(relevant['/api/v1/tbm/preparations/{tbm_id}/education/generate-preview']) == {'post'}
    assert sum(sum(m in {'get','post','put'} for m in v) for v in relevant.values()) == 14
    assert 'PreparationDocument' in c.get('/openapi.json').json()['components']['schemas']
    caps = c.get('/api/v1/capabilities').json()
    assert caps['tbm_preparation']['enabled'] is True
    assert caps['tbm_preparation']['generation'] is False and caps['tbm'] is False


def test_cors_for_tbm_full_app(env):
    c, db, repo, p = env
    r = c.options('/api/v1/tbm/preparations', headers={'Origin': 'http://localhost:5173',
        'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'X-Project-Key, Idempotency-Key, Content-Type'})
    assert r.status_code == 200
    assert r.headers['access-control-allow-origin'] == 'http://localhost:5173'


def test_schema_cli_no_secret_leak():
    env = {k: v for k, v in os.environ.items() if not k.startswith(('MYSQL_', 'DATABASE_URL'))}
    r = subprocess.run([sys.executable, '-m', 'app.tbm_schema', 'check'], capture_output=True, text=True, env=env)
    assert r.returncode == 2 and 'Traceback' not in r.stderr
    r = subprocess.run([sys.executable, '-m', 'app.tbm_schema', 'schema-sql'], capture_output=True, text=True)
    assert r.returncode == 0 and 'CREATE TABLE tbm_preparations' in r.stdout


def test_backup_extreme_version_rejected_without_large_allocation(env, tmp_path):
    c, db, repo, p = env
    post(c, p)
    b = backup_snapshot(db)
    row = b['tables']['tbm_preparations'][0]
    value = json.loads(row['snapshot_json'])
    value['version'] = row['version'] = 2147483647
    row['snapshot_json'] = canonical(value)
    row['snapshot_sha256'] = sha(row['snapshot_json'])
    b['hashes']['tbm_preparations'] = digest(b['tables']['tbm_preparations'])
    target = Database.for_test(tmp_path / 'extreme-target.sqlite3'); target.initialize(); ts.initialize(target)
    with pytest.raises(ValueError, match='TBM backup'):
        restore_snapshot(target, b)
    assert count(target, core.sites) == count(target, ts.preparations) == 0
    target.close()


def test_reference_identity_tampering_is_rejected_even_with_recomputed_hash(env):
    c, db, repo, p = env
    doc = post(c, p).json()
    doc['references'][0]['data']['chunk_id'] = 'different-reference'
    doc['references'][0]['sha256'] = sha(canonical(doc['references'][0]['data']))
    encoded = canonical(doc)
    with db.session(write=True) as session:
        session.execute(update(ts.preparations).values(snapshot_json=encoded, snapshot_sha256=sha(encoded)))
    r = c.get('/api/v1/tbm/preparations/' + doc['tbm_id'])
    assert r.status_code == 503 and r.json()['error']['code'] == 'TBM_SNAPSHOT_INVALID'
