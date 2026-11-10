"""Optional actual pinned BM25 over TCP; source data and chat server are synthetic.

BACKEND_ANALYSIS_TEST_ROOT points at the trusted analysis checkout. Without it
these cases are SKIPPED, never counted as a real search-module integration pass.
"""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import threading
import time

import pytest
import uvicorn

from app.analysis_search import AnalysisBM25Search, FIELDS, normalized
from app.db import Database
from app.ingest import HEADERS, ingest
from app.main import create_app
from app.providers import LocalChatProvider
from app.repository import Repository


@contextmanager
def api_server(app):
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.02)
        assert server.started
        yield f'http://127.0.0.1:{port}'
    finally:
        server.should_exit=True;thread.join(timeout=5);sock.close()
        assert not thread.is_alive()


@contextmanager
def synthetic_chat_server():
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            assert self.path=='/v1/chat/completions'
            length=int(self.headers['Content-Length']);assert 0<length<100000
            payload=json.loads(self.rfile.read(length));calls.append(payload)
            source=json.loads(payload['messages'][1]['content'])['reference_passages'][0]
            content={'candidates':[{'hazard':'합성 검토 위험','suggested_current_measures':'합성 과거 조치',
                'proposed_reduction_measures':['합성 제안 조치'],'citation_chunk_ids':[source['chunk_id']]}]}
            body=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(content)}}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}/v1',calls
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.mark.parametrize('mode',['A','B'])
def test_actual_analysis_module_http_workflow(tmp_path,monkeypatch,mode):
    analysis_root=os.environ.get('BACKEND_ANALYSIS_TEST_ROOT')
    if not analysis_root:pytest.skip('Trusted analysis checkout not configured; not a module integration pass.')
    if not shutil.which('node'):pytest.skip('Node not installed; not a client transport pass.')
    steps=['대차 운반','전기 점검','제품 도장','물품 분류','제품 검수']
    rows=[dict(zip(HEADERS,[f'SYN-{i}',step,f'합성 위험 {i}','합성 유형',None,None,'미평가',None]))
          for i,step in enumerate(steps,1)]
    sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
    db=Database.for_test(tmp_path/'actual-search.sqlite3');db.initialize()
    ingest(db,{'source_name':'synthetic-http.xlsx','sheet_name':'synthetic','sha256':sha,'headers':HEADERS,'records':rows})
    repo=Repository(db);documents=[]
    for i,row in enumerate(rows,1):
        meta={en:normalized(row[kr]) for en,kr in FIELDS.items()};meta['source_type']='company_risk_assessment'
        documents.append({'document_id':f'DOC-{i:05d}','metadata':meta,'source_ids':[row['관리번호']],
            'source_count':1,'source_records':[{'source_id':row['관리번호'],'source_row':i+1}],
            'search_text_work':f"작업 단계: {meta['work_step']}",
            'search_text_work_risk':f"작업 단계: {meta['work_step']}\n유해·위험요인: {meta['risk_factor']}"})
    path=tmp_path/'synthetic-documents.jsonl'
    path.write_text('\n'.join(json.dumps(d,ensure_ascii=False) for d in documents),encoding='utf-8')
    provider=AnalysisBM25Search.from_paths(repo,analysis_root=analysis_root,data_path=path,source_sha256=sha,mode=mode)
    expected=provider.retriever.search(query='대차 운반',top_k=5)
    assert expected and expected[0]['document_id']=='DOC-00001'
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED','1');token=secrets.token_hex(24)
    try:
        with synthetic_chat_server() as (model_url,calls):
            model=LocalChatProvider(base_url=model_url,model='synthetic-protocol-NOT-LLM',egress_reviewed=True)
            app=create_app(database=db,api_key=token,search_provider=provider,draft_provider=model)
            with api_server(app) as base:
                result=subprocess.run(['node','tests/client/analysis-http-workflow.mjs'],
                    cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=30,
                    env={**os.environ,'TEST_BASE_URL':base,'TEST_PROJECT_KEY':token,
                         'TEST_BM25_MODE':mode,'TEST_EXPECTED_SEARCH':json.dumps([
                             [x['document_id'],x['score']] for x in expected])})
                assert result.returncode==0,result.stderr
                report=json.loads(result.stdout)
                assert report['status']=='passed' and report['client_requests']>=20
                assert token not in result.stdout+result.stderr
                assert repo.summary()['source_records']==5 and repo.summary()['assessments']==1
                assert len(calls)==1  # Replay/preview/check/save/export did not call the model again.
                print(json.dumps(report))
    finally:db.close()
