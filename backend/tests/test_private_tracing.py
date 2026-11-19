import asyncio
from datetime import datetime, timezone
import json
from threading import Event, Timer
from time import perf_counter
from uuid import UUID, uuid4

import httpx
import pytest

from app import private_tracing as tracing
from app.providers import LocalChatProvider
from test_tbm_generation import generated, preview, env

SECRET = 'SYNTHETIC-COMPANY-ORIGINAL-CONTENT'
PASSWORD = 'SYNTHETIC-ACCOUNT-PASSWORD'
KEY = 'synthetic-langsmith-key-only-0001'


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    tracing.shutdown()
    monkeypatch.setenv('SAFEMATE_LANGSMITH_ENABLED', '0')
    yield
    tracing.shutdown()


def capture(monkeypatch, handler=None, capacity=128):
    requests = []
    def receive(request):
        requests.append(request)
        return handler(request) if handler else httpx.Response(200, json={})
    transport = tracing.LangSmithTransport(tracing.Settings(KEY), transport=httpx.MockTransport(receive))
    recorder = tracing.Recorder(transport, capacity=capacity)
    monkeypatch.setattr(tracing, '_recorder', recorder)
    return recorder, requests


def bodies(requests):
    return [json.loads(r.content) for r in requests]


def test_default_and_standard_autotracing_flags_cannot_enable_egress(monkeypatch):
    monkeypatch.setenv('LANGSMITH_TRACING', 'true')
    monkeypatch.setenv('LANGCHAIN_TRACING_V2', 'true')
    monkeypatch.setenv('LANGSMITH_API_KEY', KEY)
    tracing.configure_from_env()
    @tracing.trace_stage('assessment.generate')
    def call(value): return value
    assert call(SECRET) == SECRET
    assert tracing.status()['enabled'] is False


@pytest.mark.parametrize('endpoint', ['http://api.smith.langchain.com', 'https://attacker.invalid',
    'https://api.smith.langchain.com@attacker.invalid', 'https://api.smith.langchain.com/runs?token=x',
    'https://api.smith.langchain.com:444', 'https://api.smith.langchain.com/'])
def test_destination_is_closed_allowlist(endpoint):
    with pytest.raises(ValueError): tracing.Settings(KEY, endpoint)


def test_invalid_or_missing_configuration_fails_closed_without_business_failure(monkeypatch):
    monkeypatch.setenv('SAFEMATE_LANGSMITH_ENABLED', '1')
    monkeypatch.delenv('LANGSMITH_API_KEY', raising=False)
    tracing.configure_from_env()
    assert tracing.status()['state'] == 'not_configured'
    @tracing.trace_stage('work.input')
    def call(): return SECRET
    assert call() == SECRET
    with pytest.raises(ValueError): tracing.Settings(KEY, workspace=SECRET)
    assert KEY not in repr(tracing.Settings(KEY))


def test_nested_sync_spans_send_no_input_output_account_or_exception_text(monkeypatch):
    recorder, requests = capture(monkeypatch)
    @tracing.trace_stage('retrieval.search')
    def child(query, **kwargs):
        raise ValueError(SECRET + PASSWORD)
    @tracing.trace_stage('assessment.search')
    def parent(query, **kwargs):
        return child(query, **kwargs)
    with pytest.raises(ValueError, match=SECRET): parent(SECRET, user=PASSWORD, authorization=PASSWORD)
    assert recorder.flush()
    payload = bodies(requests)
    serialized = json.dumps(payload)
    assert SECRET not in serialized and PASSWORD not in serialized and KEY not in serialized
    starts = [b for b in payload if 'start_time' in b]
    assert starts[1]['parent_run_id'] == starts[0]['id']
    assert starts[1]['trace_id'] == starts[0]['trace_id']
    by_id = {b['id']:b for b in starts}
    for request in requests:
        if request.method == 'PATCH':
            end = json.loads(request.content)
            start = by_id[request.url.path.rsplit('/',1)[-1]]
            assert end['trace_id'] == start['trace_id']
            assert end['dotted_order'] == start['dotted_order']
            assert end.get('parent_run_id') == start.get('parent_run_id')
    assert all(b.get('inputs', {}) == {} and b.get('outputs', {}) == {} for b in payload)
    assert all(b.get('error') in (None, 'operation_failed') for b in payload)
    assert all(r.headers['x-api-key'] == KEY and r.url.host == 'api.smith.langchain.com' for r in requests)
    assert all(UUID(b['id']) for b in starts)


def test_async_concurrency_and_cancellation_preserve_parent_and_business_result(monkeypatch):
    recorder, requests = capture(monkeypatch)
    @tracing.trace_stage('model.chat')
    async def child(value):
        await asyncio.sleep(0)
        if value == PASSWORD: raise asyncio.CancelledError(SECRET)
        return {'private': value}
    @tracing.trace_stage('assessment.generate')
    async def parent(value): return await child(value)
    async def run():
        good, cancelled = await asyncio.gather(parent(SECRET), parent(PASSWORD), return_exceptions=True)
        assert good == {'private': SECRET} and isinstance(cancelled, asyncio.CancelledError)
    asyncio.run(run())
    assert recorder.flush()
    payload = bodies(requests)
    starts = [b for b in payload if 'start_time' in b]
    roots = [b for b in starts if 'parent_run_id' not in b]
    assert len(roots) == 2 and roots[0]['trace_id'] != roots[1]['trace_id']
    by_id = {b['id']: b for b in starts}
    for child in starts:
        if 'parent_run_id' in child:
            assert child['trace_id'] == by_id[child['parent_run_id']]['trace_id']
    assert any(b.get('error') == 'operation_cancelled' for b in payload)
    assert SECRET not in json.dumps(payload) and PASSWORD not in json.dumps(payload)


def test_real_local_model_adapter_wire_is_private_and_unchanged(monkeypatch):
    recorder, requests = capture(monkeypatch)
    local_calls = []
    def model(request):
        local_calls.append(request)
        return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':SECRET}}]})
    provider = LocalChatProvider(base_url='http://127.0.0.1:12345/v1', model='synthetic-private-model',
        egress_reviewed=True, transport=httpx.MockTransport(model))
    result = asyncio.run(provider.json_chat(PASSWORD, {'company':SECRET}, {'type':'object'}))
    assert result == SECRET and SECRET in local_calls[0].content.decode()
    assert recorder.flush()
    assert len(requests) == 2
    assert all(x not in json.dumps(bodies(requests)) for x in [SECRET,PASSWORD,'synthetic-private-model'])


def test_remote_failure_and_redirect_never_change_business_or_follow_location(monkeypatch, caplog):
    recorder, requests = capture(monkeypatch, lambda r: httpx.Response(302,
        headers={'location':'https://attacker.invalid/'+PASSWORD}, text=SECRET))
    @tracing.trace_stage('tbm.generate')
    def call(): return SECRET
    assert call() == SECRET and recorder.flush()
    assert recorder.failed == 2 and len(requests) == 2
    assert all(r.url.host == 'api.smith.langchain.com' for r in requests)
    assert SECRET not in caplog.text and PASSWORD not in caplog.text


def test_queue_is_bounded_and_slow_transport_never_blocks_application(monkeypatch):
    entered, release = Event(), Event()
    def slow(request):
        entered.set(); release.wait(2)
        return httpx.Response(200)
    recorder, requests = capture(monkeypatch, slow, capacity=1)
    @tracing.trace_stage('tbm.input')
    def call(): return SECRET
    start = perf_counter()
    for _ in range(100): assert call() == SECRET
    assert perf_counter() - start < .5
    assert recorder.dropped > 0 and recorder.queue.qsize() <= 1
    release.set(); assert recorder.flush()


def test_non_allowlisted_stage_is_rejected():
    with pytest.raises(ValueError): tracing.trace_stage(SECRET)


def test_shutdown_drains_completed_span_before_closing_transport(monkeypatch):
    entered, release = Event(), Event()
    def slow(request):
        entered.set()
        assert release.wait(2)
        return httpx.Response(200)
    recorder, requests = capture(monkeypatch, slow)
    @tracing.trace_stage('assessment.generate')
    def call(): return SECRET
    assert call() == SECRET
    assert entered.wait(1)
    timer = Timer(.05, release.set)
    timer.start()
    try:
        recorder.close()
    finally:
        release.set()
        timer.join()
    assert [r.method for r in requests] == ['POST', 'PATCH']
    assert recorder.dropped == 0 and recorder.sent == 2
    assert not recorder.worker.is_alive()
    assert SECRET not in json.dumps(bodies(requests))


def test_shutdown_timeout_is_bounded_and_drops_unsent_queue(monkeypatch):
    entered, release = Event(), Event()
    def stalled(request):
        entered.set()
        release.wait(5)
        return httpx.Response(200)
    recorder, requests = capture(monkeypatch, stalled)
    @tracing.trace_stage('assessment.generate')
    def call(): return SECRET
    assert call() == SECRET and entered.wait(1)
    start = perf_counter()
    try:
        recorder.close()
        assert perf_counter() - start < 2.8
        assert recorder.dropped == 1 and recorder.queue.empty()
        assert call() == SECRET
        assert recorder.queue.empty()
    finally:
        release.set()
        recorder.worker.join(2)
    assert not recorder.worker.is_alive()
    assert [r.method for r in requests] == ['POST']


def test_real_search_api_failure_is_traced_without_query_or_http_identity(client, monkeypatch):
    recorder, requests = capture(monkeypatch)
    response = client.post('/api/v1/search/risk-candidates', json={'query':SECRET},
                           headers={'User-Agent':PASSWORD, 'X-Request-ID':PASSWORD})
    assert response.status_code == 503 and recorder.flush()
    payload = bodies(requests)
    assert payload[0]['name'] == 'assessment.search'
    assert payload[-1]['error'] == 'operation_failed'
    assert SECRET not in json.dumps(payload) and PASSWORD not in json.dumps(payload)


def test_real_tbm_generation_api_response_and_db_identifiers_do_not_enter_trace(generated, monkeypatch):
    client, db, document, model = generated
    recorder, requests = capture(monkeypatch)
    response = preview(client, document)
    assert response.status_code == 200 and recorder.flush()
    payload = bodies(requests)
    assert payload[0]['name'] == 'tbm.generate'
    assert document['tbm_id'] not in json.dumps(payload)
    assert all(not b.get('inputs') and not b.get('outputs') for b in payload)


def test_from_env_does_not_read_or_send_other_environment_values(monkeypatch):
    created = []
    monkeypatch.setenv('SAFEMATE_LANGSMITH_ENABLED', '1')
    monkeypatch.setenv('LANGSMITH_API_KEY', KEY)
    monkeypatch.setenv('DATABASE_URL', SECRET)
    monkeypatch.setenv('LANGCHAIN_RUNS_ENDPOINTS', json.dumps({'https://attacker.invalid':PASSWORD}))
    class Sink:
        def __init__(self, settings): created.append(settings)
        def send(self, event): pass
        def close(self): pass
    monkeypatch.setattr(tracing, 'LangSmithTransport', Sink)
    tracing.configure_from_env()
    assert len(created) == 1 and created[0].endpoint == 'https://api.smith.langchain.com'
    assert SECRET not in repr(created) and PASSWORD not in repr(created)

