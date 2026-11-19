import json
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from app import private_tracing as trace
from app.team_continuity import create_router
from scripts.start_team_store import private_trace_env


def test_private_key_file_opt_in_and_no_autotracing(tmp_path, monkeypatch):
    key=tmp_path/'key';key.write_text('synthetic-secret-key-00000001')
    env=private_trace_env({'private_langsmith_enabled':True,'private_langsmith_key_file':str(key)})
    assert env['SAFEMATE_LANGSMITH_ENABLED']=='1'
    assert not env['LANGSMITH_API_KEY'] and env['LANGSMITH_TRACING']=='false'
    settings=[]
    class Sink:
        def __init__(self,s):settings.append(s)
        def send(self,e):pass
        def close(self):pass
    trace.shutdown()
    for k,v in env.items():monkeypatch.setenv(k,v)
    monkeypatch.setattr(trace,'LangSmithTransport',Sink)
    try:
        trace.configure_from_env()
        assert trace.status()['enabled'] and len(settings)==1
        assert settings[0].api_key==key.read_text()
        assert key.read_text() not in repr(settings)
    finally:trace.shutdown()


def test_disabled_startup_clears_inherited_key():
    env=private_trace_env({})
    assert env['LANGSMITH_API_KEY']=='' and env['SAFEMATE_LANGSMITH_ENABLED']=='0'


def test_missing_private_key_is_rejected(tmp_path):
    with pytest.raises(ValueError):private_trace_env({'private_langsmith_enabled':True,'private_langsmith_key_file':str(tmp_path/'missing')})


def test_delivery_receipt_has_only_closed_schema(tmp_path,monkeypatch):
    from datetime import datetime,timezone
    from uuid import uuid4
    file=tmp_path/'receipts.jsonl';monkeypatch.setenv('SAFEMATE_LANGSMITH_RECEIPT_FILE',str(file))
    sent=[]
    transport=trace.LangSmithTransport(trace.Settings('synthetic-secret-key-00000001'),transport=httpx.MockTransport(lambda r:(sent.append(r) or httpx.Response(202))))
    now=datetime.now(timezone.utc);uid=str(uuid4())
    try:transport.send(trace.TraceEvent('start',uid,uid,None,now.strftime('%Y%m%dT%H%M%S%fZ')+uid,'model.chat',now))
    finally:transport.close()
    data=json.loads(file.read_text())
    assert set(data)=={'phase','span_id','trace_id','parent_id','stage','timestamp','duration_ms','outcome','accepted'}
    assert 'synthetic-secret-key' not in file.read_text()
    assert json.loads(sent[0].content)['inputs']=={}


def test_traced_rollout_keeps_all_previous_tokens_and_frontend():
    def upstream(r):
        if r.url.path=='/tbm/api/status':return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'token':str(r.url.port),'database':'mysql'}).encode()),headers={'Content-Type':'application/json'})
        return httpx.Response(200,stream=httpx.ByteStream(str(r.url.port).encode()))
    app=create_router(api_target='http://127.0.0.1:8045',tbm_target='http://127.0.0.1:8047',port=8046,transport=httpx.MockTransport(upstream))
    with TestClient(app) as c:
        assert c.get('/assets/app.js').text=='8041'
        assert c.get('/api/v1/capabilities').text=='8045'
        assert c.get('/tbm/api/status').json()['token']=='8047'
        for port in (8040,8041,8047):
            assert c.post('/tbm/api/preview',headers={'X-TBM-Token':str(port)}).text==str(port)
