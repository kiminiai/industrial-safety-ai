"""Synthetic transport/SQLite tests, NOT provider API or live MySQL evidence."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
from urllib.parse import quote
import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import mysql
from app import tables as t
from app.db import Database
from app.errors import DomainError
from app.repository import Repository
from app.models import DraftRequest
from app.generation import DraftService
from app.public_sources import PublicSource, stage_public_source
from app.public_acquisition import CollectionPlan, collect, resolve_public, strict_json
from app.public_corpus import (PublicHandoff, PublicExcerpt, ingest_public,
    list_public, public_chunk, ensure_source_purpose, install_public_routes)


def source(**kw):
    data = dict(source_id='TEST-01', title='합성 자료', publisher='테스트 기관',
        source_url='https://www.data.go.kr/data/15139398/openapi.do', usage='common',
        content_kind='accident_case', logistics_applicability='applicable',
        reuse_review='allowed', reuse_basis='합성 시험 자료; 실제 이용허락 판정 아님')
    return PublicSource(**(data | kw))


def plan(**kw):
    return CollectionPlan(**(dict(source=source(),
        endpoint='https://apis.data.go.kr/test-only/not-a-provider-endpoint',
        mode='json_pages', item_path=['items'], page_size=2, max_pages=3) | kw))


def run(plan_, root, handler, **kw):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return collect(plan_, root, client=client, resolver=lambda host: None, sleep=lambda _: None, **kw)


def test_pages_stage_and_dedupe(tmp_path):
    seen = []
    def handler(req):
        page = int(req.url.params['pageNo']); seen.append(page)
        return httpx.Response(200, json={'items': [{'id': 'A'}, {'id': 'B'}] if page == 1 else []})
    first = run(plan(), tmp_path, handler)
    assert first['status'] == 'complete' and first['records'] == 2 and seen == [1, 2]
    assert first['http_attempt_count'] == 2
    assert first['http_status_codes'] == [200, 200]
    assert first['api_called'] and not first['db_ingested'] and not first['generation_ready']
    hashes = {x.name for x in tmp_path.glob('*.bin')}
    again = run(plan(), tmp_path, handler)
    assert again['status'] == 'complete' and hashes == {x.name for x in tmp_path.glob('*.bin')}
    assert len(list(tmp_path.glob('collection-*.json'))) == 2
    assert not list(tmp_path.glob('.download-*'))


def test_total_and_success_contract(tmp_path):
    def handler(req):
        page = int(req.url.params['pageNo'])
        return httpx.Response(200, json={'code': '00', 'total': 3,
            'items': [{'id': 1}, {'id': 2}] if page == 1 else [{'id': 3}]})
    result = run(plan(total_path=['total'], success_path=['code']), tmp_path, handler)
    assert result['status'] == 'complete' and len(result['pages']) == 2 and result['records'] == 3


@pytest.mark.parametrize('error', [401, 403, 404, 301, 302, 307, 308])
def test_nonretry_and_redirect_blocked(tmp_path, error):
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(error, headers={'Location': 'http://127.0.0.1/secret'})
    result = run(plan(), tmp_path, handler)
    assert result['status'] == 'failed' and len(calls) == 1
    assert result['http_attempt_count'] == 1
    assert result['http_status_codes'] == [error]
    assert not list(tmp_path.glob('*.bin'))


@pytest.mark.parametrize('status', [429, 500, 502, 503, 504])
def test_transient_retries_bounded(tmp_path, status):
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(status if len(calls) < 3 else 200, json={'items': []}, headers={'Retry-After': '999999'})
    delays = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = collect(plan(), tmp_path, client=client, resolver=lambda _: None, sleep=delays.append)
    assert result['status'] == 'complete' and len(calls) == 3 and delays == [30, 30]
    assert result['http_attempt_count'] == 3
    assert result['http_status_codes'] == [status, status, 200]


def test_network_failure_no_leak(tmp_path):
    def handler(req):
        raise httpx.ConnectError('SECRET_SHOULD_NOT_BE_RETURNED', request=req)
    result = run(plan(), tmp_path, handler)
    assert result['error_code'] == 'PUBLIC_NETWORK_FAILED'
    assert result['http_status_codes'] == []
    assert result['http_attempt_count'] == 3
    assert 'SECRET_SHOULD_NOT' not in json.dumps(result)


def test_failed_resolution_is_distinct_from_http_attempts(tmp_path):
    def resolver(_):
        raise DomainError('PUBLIC_DNS_FAILED', 'Synthetic resolution failure', 503)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('No HTTP expected'))) as client:
        result = collect(plan(), tmp_path, client=client, resolver=resolver)
    assert result['status'] == 'failed' and result['error_code'] == 'PUBLIC_DNS_FAILED'
    assert result['http_attempt_count'] == 0 and result['api_called'] is False
    assert result['http_status_codes'] == []


def test_rejected_status_receipt_never_includes_credentials_or_error_body(tmp_path):
    key = 'synthetic-private-api-key'
    result = run(plan(key_env='KOSHA_SERVICE_KEY'), tmp_path,
                 lambda _: httpx.Response(403, text=key + ' PRIVATE_PROVIDER_ERROR'),
                 environ={'KOSHA_SERVICE_KEY': key})
    receipt = json.loads((tmp_path / result['receipt_filename']).read_text(encoding='utf-8'))
    assert receipt['http_status_codes'] == [403]
    assert receipt['status'] == 'failed' and receipt['records'] == 0
    assert receipt['http_attempt_count'] == 1 and receipt['api_called']
    assert not receipt['db_ingested'] and not receipt['generation_ready']
    assert key not in json.dumps(receipt) and 'PRIVATE_PROVIDER_ERROR' not in json.dumps(receipt)
    assert not list(tmp_path.glob('*.bin'))


@pytest.mark.parametrize('url', ['http://apis.data.go.kr/x', 'https://127.0.0.1/x',
    'https://apis.data.go.kr.evil.test/x', 'https://apis.data.go.kr:8443/x',
    'https://u:p@apis.data.go.kr/x', 'https://apis.data.go.kr/x#frag',
    'https://apis.data.go.kr/x?ServiceKey=secret', 'https://apis.data.go.kr/x?pageNo=1'])
def test_disallowed_endpoints(url):
    with pytest.raises(ValueError): plan(endpoint=url)


@pytest.mark.parametrize('address', ['127.0.0.1', '10.0.0.1', '169.254.169.254', '::1', 'fc00::1'])
def test_dns_private_blocked(monkeypatch, address):
    monkeypatch.setattr('socket.getaddrinfo', lambda *a, **kw: [(0, 0, 0, '', (address, 443))])
    with pytest.raises(DomainError): resolve_public('apis.data.go.kr')


def test_missing_key_no_request(tmp_path):
    with pytest.raises(DomainError) as exc:
        run(plan(key_env='KOSHA_SERVICE_KEY'), tmp_path, lambda _: pytest.fail('No HTTP expected'), environ={})
    assert exc.value.code == 'PUBLIC_API_KEY_MISSING'


@pytest.mark.parametrize('encoded', [False, True])
def test_key_only_request_not_artifacts(tmp_path, encoded):
    key = 'synthetic-test-key+/='
    def handler(req):
        assert req.url.params['ServiceKey'] == key
        value = quote(key, safe='') if encoded else key
        return httpx.Response(200, json={'items': [], 'echo': value})
    result = run(plan(key_env='KOSHA_SERVICE_KEY'), tmp_path, handler, environ={'KOSHA_SERVICE_KEY': key})
    assert result['error_code'] == 'PUBLIC_RESPONSE_CONTAINS_SECRET'
    assert not list(tmp_path.glob('*.bin'))
    assert all(key not in f.read_text(encoding='utf-8') for f in tmp_path.glob('*.json'))


@pytest.mark.parametrize('body,code', [
    (b'<html>Error</html>', 'PUBLIC_JSON_INVALID'),
    (b'{"items":[],"items":[]}', 'PUBLIC_JSON_INVALID'),
    (b'{"items":[],"x":NaN}', 'PUBLIC_JSON_INVALID'),
    (b'{"items":{}}', 'PUBLIC_RESPONSE_SCHEMA_MISMATCH'),
    (b'{"items":["text"]}', 'PUBLIC_RESPONSE_SCHEMA_MISMATCH'),
    (b'{"items":[{},{},{}]}', 'PUBLIC_PAGE_SIZE_MISMATCH')])
def test_bad_payload_not_archived(tmp_path, body, code):
    result = run(plan(), tmp_path, lambda _: httpx.Response(200, content=body))
    assert result['error_code'] == code and not list(tmp_path.glob('*.bin'))


def test_provider_error_no_false_success(tmp_path):
    result = run(plan(success_path=['code']), tmp_path,
        lambda _: httpx.Response(200, json={'code': 'SERVICE_KEY_ERROR', 'items': []}))
    assert result['error_code'] == 'PUBLIC_PROVIDER_ERROR'


def test_partial_not_complete(tmp_path):
    result = run(plan(max_pages=1), tmp_path, lambda _: httpx.Response(200, json={'items': [{'id': 1}]}))
    assert result['status'] == 'partial' and result['reason'] == 'PAGE_LIMIT_REACHED'


def test_repeat_actual_items_even_if_page_field_changes(tmp_path):
    result = run(plan(), tmp_path, lambda r: httpx.Response(200,
        json={'page': r.url.params['pageNo'], 'items': [{'id': 1}]}))
    assert result['error_code'] == 'PUBLIC_REPEATED_PAGE' and len(result['pages']) == 1


def test_total_change_fails_without_counting_rejected_page(tmp_path):
    result = run(plan(total_path=['total']), tmp_path, lambda r: httpx.Response(200,
        json={'total': 5 if r.url.params['pageNo'] == '1' else 6,
              'items': [{'id': r.url.params['pageNo']}]}))
    assert result['error_code'] == 'PUBLIC_TOTAL_CHANGED_OR_INVALID' and result['records'] == 1


@pytest.mark.parametrize('options,code', [({'max_response_bytes': 4}, 'PUBLIC_RESPONSE_TOO_LARGE'),
                                         ({'max_run_bytes': 4}, 'PUBLIC_RUN_SIZE_LIMIT')])
def test_size_limits(tmp_path, options, code):
    result = run(plan(**options), tmp_path, lambda _: httpx.Response(200, json={'items': []}))
    assert result['error_code'] == code and not list(tmp_path.glob('*.bin'))


def test_file_signature_and_expected_hash(tmp_path):
    payload = b'%PDF-1.7\nsynthetic-not-a-real-document'
    p = plan(mode='file', item_path=None, file_kind='pdf', source=source(expected_sha256=hashlib.sha256(payload).hexdigest()))
    result = run(p, tmp_path, lambda _: httpx.Response(200, content=payload))
    assert result['status'] == 'complete' and not result['api_called']
    bad = run(p, tmp_path, lambda _: httpx.Response(200, content=b'<html>Error</html>'))
    assert bad['error_code'] == 'PUBLIC_FILE_IS_ERROR_PAGE'


def test_file_download_retains_provider_attachment_query(tmp_path):
    payload = b'%PDF-1.7\nsynthetic-provider-attachment'
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.params.get('file_seq') != '12345' or request.url.params.get('bbs_id') != 'LOCAL1':
            return httpx.Response(200, content=b'<html>Attachment not found</html>')
        assert request.url.params.get('format') == 'pdf'
        return httpx.Response(200, content=payload)
    configured = plan(mode='file', item_path=None, file_kind='pdf', params={'format': 'pdf'},
        endpoint='https://www.moel.go.kr/common/downloadFile.do?bbs_id=LOCAL1&file_seq=12345')
    result = run(configured, tmp_path, handler)
    assert result['status'] == 'complete'
    assert len(calls) == 1
    assert (tmp_path / (hashlib.sha256(payload).hexdigest() + '.bin')).read_bytes() == payload


def test_paged_download_keeps_endpoint_filters_with_paging_and_private_key(tmp_path):
    seen = []
    key = 'synthetic-only-secret'
    def handler(request):
        values = request.url.params
        assert values.get_list('category') == ['guide', 'case']
        assert values['label'] == '작업 + 점검' and values['empty'] == ''
        assert values['format'] == 'json' and values['ServiceKey'] == key
        assert values['numOfRows'] == '2'
        seen.append(values['pageNo'])
        return httpx.Response(200, json={'items': [{'id': 1}] if values['pageNo'] == '1' else []})
    configured = plan(endpoint='https://apis.data.go.kr/example?category=guide&category=case&label=%EC%9E%91%EC%97%85%20%2B%20%EC%A0%90%EA%B2%80&empty=',
                      params={'format': 'json'}, key_env='TEST_PUBLIC_KEY')
    result = run(configured, tmp_path, handler, environ={'TEST_PUBLIC_KEY': key})
    assert result['status'] == 'complete' and seen == ['1', '2']
    assert all(key not in file.read_text(encoding='utf-8') for file in tmp_path.glob('*.json'))


@pytest.mark.parametrize('key', ['format', 'Format'])
def test_duplicate_endpoint_and_config_parameter_is_rejected(key):
    with pytest.raises(ValueError):
        plan(endpoint='https://apis.data.go.kr/example?format=xml', params={key: 'json'})


@pytest.fixture
def public_db(tmp_path):
    db = Database.for_test(tmp_path / 'public.sqlite3'); db.initialize()
    yield db
    db.close()


def handoff(tmp_path, usage='common', **kw):
    raw = tmp_path / f'raw-{usage}.txt'; raw.write_text('합성 원문\n첫째\n둘째', encoding='utf-8')
    staged = stage_public_source(source(usage=usage), raw, tmp_path/'archive')
    obj = dict(source=source(usage=usage), raw_sha256=staged['raw_sha256'],
        extraction_version='synthetic-1', reviewed_by='synthetic-reviewer',
        excerpts=[dict(excerpt_id='p1-1', locator='합성 1쪽', text=' 합성 첫째\n둘째 ', work_tags=['합성 작업'])])
    return PublicHandoff(**(obj | kw)), tmp_path/'archive'


def test_import_idempotent_schema_unchanged(public_db, tmp_path):
    h, root = handoff(tmp_path)
    first = ingest_public(public_db, h, root); second = ingest_public(public_db, h, root)
    assert first['inserted'] == 1 and second['inserted'] == 0 and second['skipped'] == 1
    assert first['chunk_ids'] == second['chunk_ids'] and not first['search_indexed']
    public_db.check_ready(deep=True)
    assert Repository(public_db).summary()['hazard_catalog'] == 0
    assert Repository(public_db).chunk(first['chunk_ids'][0])['text'] == ' 합성 첫째\n둘째 '


def test_purpose_filter_common_once(public_db, tmp_path):
    ids = {}
    for usage in ('common', 'risk_assessment', 'tbm'):
        h, root = handoff(tmp_path, usage)
        ids[usage] = ingest_public(public_db, h, root)['chunk_ids'][0]
    assert list_public(public_db, 'risk_assessment')['total'] == 2
    assert list_public(public_db, 'tbm')['total'] == 2
    for purpose, forbidden in [('risk_assessment', 'tbm'), ('tbm', 'risk_assessment')]:
        with pytest.raises(DomainError): public_chunk(public_db, ids[forbidden], purpose)
    common = public_chunk(public_db, ids['common'], 'tbm')
    assert common['source_url'] == source().source_url and common['locator'] == '합성 1쪽'


@pytest.mark.parametrize('change', [dict(reuse_review='pending'), dict(reuse_review='reference_only'),
    dict(reuse_review='prohibited'), dict(reuse_basis=None), dict(logistics_applicability='pending'),
    dict(logistics_applicability='out_of_scope'), dict(content_kind='video_link'),
    dict(content_kind='background_statistic'), dict(content_kind='image_dataset')])
def test_unreviewed_not_generation_corpus(tmp_path, change):
    with pytest.raises(ValueError): handoff(tmp_path, source=source(**change))


def test_raw_hash_mismatch_no_db_write(public_db, tmp_path):
    h, root = handoff(tmp_path)
    (root/f'{h.raw_sha256}.bin').write_bytes(b'changed')
    with pytest.raises(DomainError): ingest_public(public_db, h, root)
    assert Repository(public_db).summary()['source_documents'] == 0


def test_repeat_integrity_conflict(public_db, tmp_path):
    h, root = handoff(tmp_path)
    result = ingest_public(public_db, h, root)
    with public_db.session(write=True) as session:
        session.execute(update(t.document_chunks).where(t.document_chunks.c.chunk_id == result['chunk_ids'][0]).values(text='corrupt'))
    with pytest.raises(DomainError) as exc: ingest_public(public_db, h, root)
    assert exc.value.code == 'PUBLIC_SNAPSHOT_CONFLICT'
    with pytest.raises(DomainError): list_public(public_db, 'tbm')


def test_raw_symlink_block(public_db, tmp_path):
    h, root = handoff(tmp_path)
    try:
        (tmp_path/'alias').symlink_to(root, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, 'winerror', None) == 1314:
            pytest.skip('OS symlink privilege unavailable; symlink protection NOT verified')
        raise
    with pytest.raises(DomainError): ingest_public(public_db, h, tmp_path/'alias')


@pytest.mark.parametrize('text', ['', '   ', '\x00', '\ud800'])
def test_bad_excerpt_text(text):
    with pytest.raises(ValueError): PublicExcerpt(excerpt_id='x', locator='p1', text=text)


def test_duplicate_excerpt_rejected(tmp_path):
    item = dict(excerpt_id='x', locator='p1', text='text')
    with pytest.raises(ValueError): handoff(tmp_path, excerpts=[item, item])


def test_local_generation_blocks_tbm_only_before_provider(public_db, tmp_path):
    class Provider:
        name = 'synthetic'; local_only = True
        async def generate(self, **kw): pytest.fail('TBM-only data must not be sent to risk generation.')
    h, root = handoff(tmp_path, 'tbm')
    result = ingest_public(public_db, h, root)
    service = DraftService(Repository(public_db), Provider())
    with pytest.raises(DomainError) as exc:
        asyncio.run(service.generate(DraftRequest(work_text='합성 작업', chunk_ids=result['chunk_ids'])))
    assert exc.value.code == 'PUBLIC_PURPOSE_MISMATCH'
    assert Repository(public_db).summary()['assessments'] == 0


def test_router_auth_and_metadata(public_db, tmp_path):
    h, root = handoff(tmp_path); result = ingest_public(public_db, h, root)
    app = FastAPI()
    async def guard(x_project_key: str | None = Header(None)):
        if x_project_key != 'synthetic-key': raise DomainError('UNAUTHORIZED', 'key required', 401)
    @app.exception_handler(DomainError)
    async def error(_, exc): return JSONResponse({'error': {'code': exc.code}}, status_code=exc.status)
    router = APIRouter(prefix='/api/v1', dependencies=[Depends(guard)])
    install_public_routes(router, Repository(public_db)); app.include_router(router)
    with TestClient(app) as c:
        url = '/api/v1/public-sources/chunks'
        assert c.get(url, params={'purpose': 'tbm'}).status_code == 401
        c.headers['X-Project-Key'] = 'synthetic-key'
        assert c.get(url).status_code == 422
        response = c.get(url, params={'purpose': 'tbm'})
        assert response.status_code == 200 and response.json()['total'] == 1
        assert c.get(url+'/'+result['chunk_ids'][0], params={'purpose': 'tbm'}).status_code == 200
        assert c.get(url, params={'purpose': 'other'}).status_code == 422


def test_mysql_ddl_compiles_without_new_schema():
    assert t.SCHEMA_VERSION == 2
    for table in (t.source_documents, t.source_records, t.document_chunks):
        sql = str(CreateTable(table).compile(dialect=mysql.dialect()))
        assert 'InnoDB' in sql and 'utf8mb4' in sql


def test_invalid_unicode_api_rejected(tmp_path):
    result = run(plan(), tmp_path, lambda _: httpx.Response(200, content=b'{"items":[{"x":"\\ud800"}]}'))
    assert result['error_code'] == 'PUBLIC_JSON_INVALID'


def test_snapshot_export_matches_raw_and_routes(public_db, tmp_path):
    from app.public_corpus import export_public_snapshot
    ids = []
    for usage in ('common', 'risk_assessment', 'tbm'):
        h, root = handoff(tmp_path, usage)
        ids += ingest_public(public_db, h, root)['chunk_ids']
    out = tmp_path/'analysis'
    a = export_public_snapshot(public_db, 'risk_assessment', out)
    b = export_public_snapshot(public_db, 'risk_assessment', out)
    assert a == b and a['records'] == 2
    raw = (out/a['file']).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == a['sha256']
    records = [json.loads(line) for line in raw.splitlines()]
    assert {r['usage'] for r in records} == {'common', 'risk_assessment'}
    assert all(r['text'] == ' 합성 첫째\n둘째 ' for r in records)
    assert all(r['source_url'] == source().source_url for r in records)
    assert not a['embedding_generated'] and not a['search_indexed']


def test_common_material_generation_allowed(public_db, tmp_path):
    class Provider:
        name = 'synthetic'; local_only = True
        async def generate(self, **kw):
            return {'candidates': [{'hazard': '합성 후보', 'citation_chunk_ids': [kw['evidence'][0]['chunk_id']]}]}
    h, root = handoff(tmp_path)
    result = ingest_public(public_db, h, root)
    service = DraftService(Repository(public_db), Provider())
    generated = asyncio.run(service.generate(DraftRequest(work_text='합성 작업', chunk_ids=result['chunk_ids'])))
    assert generated['status'] == 'draft' and generated['data']['candidates'][0]['hazard'] == '합성 후보'


def test_company_ingestion_not_modified(public_db, tmp_path, source_bundle):
    from app.ingest import ingest
    ingest(public_db, source_bundle)
    repo = Repository(public_db)
    before = repo.catalog(limit=100)
    h, root = handoff(tmp_path)
    ingest_public(public_db, h, root)
    assert repo.catalog(limit=100) == before
    assert repo.summary()['hazard_catalog'] == 2
    public_db.check_ready(deep=True)


def test_pagination_bounds(public_db):
    for purpose, limit, offset in [('other', 20, 0), ('tbm', 0, 0), ('tbm', 101, 0), ('tbm', 20, -1), ('tbm', True, 0)]:
        with pytest.raises(DomainError): list_public(public_db, purpose, limit=limit, offset=offset)


def test_bad_schema_never_added_to_corpus(public_db, tmp_path):
    h, root = handoff(tmp_path)
    result = ingest_public(public_db, h, root)
    evidence = Repository(public_db).chunks(result['chunk_ids'])
    evidence[0]['sheet_name'] = 'public-excerpts-v2:common'
    with pytest.raises(DomainError): ensure_source_purpose(evidence, 'risk_assessment')


def test_overlapping_records_cannot_claim_complete(tmp_path):
    result = run(plan(total_path=['total']), tmp_path, lambda r: httpx.Response(200,
        json={'items': [{'id': 1}, {'id': 2}] if r.url.params['pageNo'] == '1' else [{'id': 2}], 'total': 3}))
    assert result['status'] == 'failed' and result['error_code'] == 'PUBLIC_DUPLICATE_RECORD'
    assert result['records'] == 2


def test_transaction_rolls_back_on_child_failure(public_db, tmp_path, monkeypatch):
    from app.db import Session
    h, root = handoff(tmp_path)
    original = Session.executemany
    def broken(self, statement, rows):
        if statement.table.name == 'document_chunks':
            raise RuntimeError('synthetic insertion failure')
        return original(self, statement, rows)
    monkeypatch.setattr(Session, 'executemany', broken)
    with pytest.raises(RuntimeError): ingest_public(public_db, h, root)
    counts = Repository(public_db).summary()
    assert counts['source_documents'] == counts['source_records'] == counts['document_chunks'] == 0


def test_concurrent_duplicate_import_is_one_document(public_db, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    h, root = handoff(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: ingest_public(public_db, h, root), range(4)))
    assert sum(x['inserted'] for x in results) == 1
    assert len({x['document_id'] for x in results}) == 1
    assert Repository(public_db).summary()['source_documents'] == 1


def test_cli_help_no_network_or_db():
    import subprocess, sys
    for module in ['app.public_acquisition', 'app.public_corpus']:
        result = subprocess.run([sys.executable, '-X', 'utf8', '-m', module, '--help'], capture_output=True, text=True,encoding='utf-8')
        assert result.returncode == 0 and 'usage:' in result.stdout
