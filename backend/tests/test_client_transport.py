"""Real TCP with actual API routes, synthetic references/search/model and a test DB."""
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
from app.main import create_app
from app.db import Database
from app.ingest import ingest
from app.repository import Repository


def test_handoff_client_http(tmp_path,source_bundle,monkeypatch):
    if not shutil.which('node'):pytest.skip('Node unavailable; not a pass')
    db=Database.for_test(tmp_path/'http.sqlite3');db.initialize();ingest(db,source_bundle)
    repo=Repository(db);ids=[r['chunk_id'] for r in repo.catalog()['items']]
    class Search:
        def search(self,query,limit):return [] if query=='SEARCH_FIXTURE_NO_RESULTS' else [{'chunk_id':c} for c in ids[:limit]]
    class Model:
        name='synthetic-contract-NOT-LLM';local_only=True
        async def generate(self,*,work_text,evidence,schema):
            return {'candidates':[{'hazard':'합성 참고 문구','suggested_current_measures':None,
              'proposed_reduction_measures':['합성 제안'],'citation_chunk_ids':[evidence[0]['chunk_id']]}]}
    monkeypatch.setenv('ASSESSMENT_EXCEL_EXPORT_ENABLED','1')  # Synthetic test only; no deployment setting change.
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED','1')
    key=secrets.token_hex(24);app=create_app(database=db,api_key=key,search_provider=Search(),draft_provider=Model())
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.02)
        assert server.started
        r=subprocess.run(['node','tests/client/http-workflow.mjs'],cwd=Path(__file__).resolve().parents[1],
          env={**os.environ,'TEST_BASE_URL':f'http://127.0.0.1:{port}','TEST_PROJECT_KEY':key},text=True,capture_output=True,timeout=30)
        assert r.returncode==0,r.stderr
        report=json.loads(r.stdout);assert report['status']=='passed' and report['client_requests']>=25
        assert repo.summary()['assessments']==1 and key not in r.stdout+r.stderr
        print(json.dumps(report))
    finally:
        server.should_exit=True;thread.join(timeout=5);sock.close();db.close()
        assert not thread.is_alive()
