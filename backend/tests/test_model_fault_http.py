"""Real loopback TCP faults, synthetic model and explicit SQLite test DB.

Never connects to the operating API, MySQL, company corpus, or actual model.
Positive actual-model evidence is recorded separately in the operating checks.
"""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import threading
import time

import httpx
import pytest
from sqlalchemy import select

from app.db import Database
from app.ingest import ingest
from app.main import create_app
from app.providers import LocalChatProvider
from app.repository import Repository
from app import tables
from conftest import KEY
from test_analysis_http_workflow import api_server


@contextmanager
def fault_server(mode, release=None):
    calls = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            calls.append('redirect-followed')
            self.send_response(500); self.end_headers()
        def do_POST(self):
            calls.append(self.path)
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            cid = json.loads(payload['messages'][1]['content'])['reference_passages'][0]['chunk_id']
            if release is not None:
                assert release.wait(timeout=3)
            if mode == 'timeout': time.sleep(.3)
            if mode == 'redirect':
                self.send_response(307)
                self.send_header('Location', f'http://127.0.0.1:{self.server.server_port}/not-followed')
                self.send_header('Content-Length', '0'); self.end_headers(); return
            candidate = {'hazard':'합성 검증 위험', 'suggested_current_measures':None,
                         'proposed_reduction_measures':['합성 검토 제안'],
                         'citation_chunk_ids':['not-selected' if mode == 'citation' else cid]}
            content = {'candidates':[] if mode == 'empty' else [candidate]}
            if mode == 'schema': content = {'not_candidates':'synthetic invalid output'}
            choice = {'finish_reason':'length' if mode == 'truncated' else 'stop',
                      'message':{'content':json.dumps(content,ensure_ascii=False)}}
            body = (b'<html>synthetic sensitive marker</html>' if mode == 'html' else
                    b'synthetic sensitive marker' if mode == 'servererror' else
                    json.dumps({'choices':[choice]},ensure_ascii=False).encode())
            self.send_response(500 if mode == 'servererror' else 200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body))); self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): pass
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try: yield f'http://127.0.0.1:{server.server_port}/v1', calls
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.mark.parametrize('mode,status,code',[
    ('redirect',502,'MODEL_HTTP_ERROR'), ('servererror',502,'MODEL_HTTP_ERROR'),
    ('html',502,'MODEL_PROTOCOL_ERROR'), ('truncated',502,'MODEL_OUTPUT_TRUNCATED'),
    ('schema',502,'INVALID_MODEL_OUTPUT'), ('citation',502,'INVALID_CITATION'),
    ('empty',422,'INSUFFICIENT_EVIDENCE'), ('timeout',504,'MODEL_TIMEOUT'),
])
def test_real_http_fault_is_persisted_and_replay_cannot_silently_regenerate(
        tmp_path, source_bundle, mode, status, code):
    db = Database.for_test(tmp_path/'synthetic-fault.sqlite3'); db.initialize()
    ingest(db,source_bundle)
    cid = Repository(db).catalog()['items'][0]['chunk_id']
    try:
        with fault_server(mode) as (base,calls):
            provider = LocalChatProvider(base_url=base,model='synthetic-fault-server',
                egress_reviewed=True,timeout=.05 if mode == 'timeout' else 3)
            app = create_app(database=db,api_key=KEY,draft_provider=provider)
            with api_server(app) as origin, httpx.Client(base_url=origin,
                    headers={'X-Project-Key':KEY},trust_env=False,timeout=5) as client:
                request = {'work_text':'합성 실패 처리 검증', 'chunk_ids':[cid]}
                headers = {'Idempotency-Key':'synthetic-http-fault-'+mode}
                response = client.post('/api/v1/drafts',json=request,headers=headers)
                assert response.status_code == status, response.text
                assert response.json()['error']['code'] == code
                assert 'synthetic sensitive marker' not in response.text
                assert response.headers['x-request-id']
                with db.session() as c:
                    records = c.execute(select(tables.ai_runs)).fetchall()
                assert len(records) == 1
                row = records[0]
                assert row['status'] == 'failed' and row['error_code'] == code
                assert math.isfinite(row['elapsed_ms']) and row['elapsed_ms'] >= 0 and row['output_json'] is None
                retry = client.post('/api/v1/drafts',json=request,headers=headers)
                assert retry.status_code == 409
                assert retry.json()['error']['code'] == 'PREVIOUS_DRAFT_FAILED'
                assert calls == ['/v1/chat/completions']
                # Failed/error runs are inspectable, never successful review packets.
                url = '/api/v1/drafts/'+row['run_id']
                assert client.get(url).json()['status'] == 'failed'
                assert client.get(url+'/review').status_code == 409
                assert client.get('/api/v1/assessments').json()['items'] == []
    finally: db.close()


def test_real_http_busy_request_has_no_orphan_run_and_releases_slot(tmp_path, source_bundle):
    db = Database.for_test(tmp_path/'synthetic-busy.sqlite3'); db.initialize(); ingest(db,source_bundle)
    cid = Repository(db).catalog()['items'][0]['chunk_id']
    release = threading.Event()
    try:
        with fault_server('valid',release) as (base,calls):
            provider = LocalChatProvider(base_url=base,model='synthetic-busy-server',
                                         egress_reviewed=True,timeout=5)
            with api_server(create_app(database=db,api_key=KEY,draft_provider=provider)) as origin, \
                 httpx.Client(base_url=origin,headers={'X-Project-Key':KEY},trust_env=False,timeout=8) as client, \
                 ThreadPoolExecutor(max_workers=1) as executor:
                request = {'work_text':'합성 동시 실행 시험','chunk_ids':[cid]}
                pending = executor.submit(client.post,'/api/v1/drafts',json=request,
                    headers={'Idempotency-Key':'synthetic-busy-first'})
                try:
                    deadline = time.monotonic()+2
                    while not calls and not pending.done() and time.monotonic()<deadline: time.sleep(.01)
                    assert calls and not pending.done()
                    response = client.post('/api/v1/drafts',json=request,
                        headers={'Idempotency-Key':'synthetic-busy-second'})
                    assert response.status_code == 429 and response.json()['error']['code'] == 'MODEL_BUSY'
                    with db.session() as c: rows=c.execute(select(tables.ai_runs)).fetchall()
                    assert len(rows)==1 and rows[0]['status']=='running'
                finally: release.set()
                assert pending.result(timeout=5).status_code == 200
                fresh = client.post('/api/v1/drafts',json=request,
                    headers={'Idempotency-Key':'synthetic-busy-after-release'})
                assert fresh.status_code == 200 and len(calls)==2
                with db.session() as c: rows=c.execute(select(tables.ai_runs)).fetchall()
                assert len(rows)==2 and all(r['status']=='succeeded' for r in rows)
    finally: release.set(); db.close()


def test_real_http_unconfigured_model_does_not_create_run(tmp_path, source_bundle):
    from app.integrations import DisabledDraft
    db = Database.for_test(tmp_path/'synthetic-disabled.sqlite3'); db.initialize(); ingest(db,source_bundle)
    try:
        cid = Repository(db).catalog()['items'][0]['chunk_id']
        with api_server(create_app(database=db,api_key=KEY,draft_provider=DisabledDraft())) as origin, \
             httpx.Client(base_url=origin,headers={'X-Project-Key':KEY},trust_env=False,timeout=5) as client:
            response=client.post('/api/v1/drafts',json={'work_text':'합성 미연결 시험','chunk_ids':[cid]})
            assert response.status_code==503 and response.json()['error']['code']=='MODEL_NOT_CONFIGURED'
            with db.session() as c: assert c.execute(select(tables.ai_runs)).fetchall()==[]
    finally: db.close()
