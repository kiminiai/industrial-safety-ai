import json
import httpx
import pytest

from app.db import Database
from scripts.store import Settings, initialize_config, main
from scripts.store_demo import prepare, sample
from scripts import store


def test_new_workspace_keeps_keys_and_resolves_paths_on_another_pc(tmp_path, monkeypatch):
    monkeypatch.delenv('MYSQL_PASSWORD', raising=False)
    path = tmp_path / 'private' / 'store.json'
    initialize_config(path)
    key_file = path.with_name('private-config.json')
    original = key_file.read_bytes()
    initialize_config(path)
    assert key_file.read_bytes() == original
    cfg = Settings(path)
    assert cfg.frontend == tmp_path / 'frontend'
    assert cfg.api_env['E5_MODEL_PATH'] == str(tmp_path / 'models/e5')
    assert cfg.api_env['SEARCH_BACKEND'] == 'e5' and cfg.key not in path.read_text()


def test_empty_demo_store_and_repeat_preserve_records_and_corpus(tmp_path):
    db = Database.for_test(tmp_path / 'empty.db')
    try:
        first = prepare(db, tmp_path)
        second = prepare(db, tmp_path)
        assert (first['inserted'], second['inserted'], second['skipped']) == (20, 0, 20)
        assert first['document_id'] == second['document_id']
        assert (tmp_path / 'synthetic.jsonl').read_bytes() == sample()[1]
    finally:
        db.close()


def test_demo_preparation_refuses_an_operating_db_before_connection(tmp_path, capsys):
    path = tmp_path / 'store.json'
    initialize_config(path)
    config = json.loads(path.read_text(encoding='utf-8'))
    config['mysql_database'] = 'store_operations'
    path.write_text(json.dumps(config), encoding='utf-8')
    assert main(['prepare-demo','--config',str(path)]) == 2
    assert '전용 DB' in capsys.readouterr().err
    assert not path.with_name('synthetic.jsonl').exists()


def configured(tmp_path, **changes):
    path = tmp_path / 'store.json'
    initialize_config(path)
    config = json.loads(path.read_text(encoding='utf-8'))
    config.update(changes)
    path.write_text(json.dumps(config), encoding='utf-8')
    return Settings(path)


def test_existing_ollama_settings_and_new_python_model_settings(tmp_path):
    old = configured(tmp_path, ollama_port=11435)
    assert old.url('llm') == old.url('ollama') == 'http://127.0.0.1:11435'
    assert old.api_env['LOCAL_LLM_STRUCTURED_SCHEMA'] == '1'
    new = configured(tmp_path, llm_backend='openai', llm_port=8001, llm_model='qwen-local-dev')
    assert new.api_env['LOCAL_LLM_BASE_URL'] == 'http://127.0.0.1:8001/v1'
    assert new.api_env['LOCAL_LLM_MODEL'] == 'qwen-local-dev'
    assert new.api_env['LOCAL_LLM_STRUCTURED_SCHEMA'] == '0'
    assert new.api_env['MODEL_MAX_TOKENS'] == '600'


@pytest.mark.parametrize('changes', [
    {'llm_backend':'remote'}, {'llm_model':''}, {'llm_port':8020},
    {'llm_port':True}, {'model_max_tokens':True}, {'model_max_tokens':0},
])
def test_model_settings_rejected_before_any_server_access(tmp_path, changes):
    with pytest.raises(ValueError): configured(tmp_path, **changes)


@pytest.mark.parametrize('kind', ['ollama','openai'])
@pytest.mark.parametrize('available', [True, False])
def test_model_check_uses_selected_server_without_inference_or_fallback(tmp_path, monkeypatch, kind, available):
    cfg = configured(tmp_path, llm_backend=kind, llm_model='selected', llm_port=8101)
    db_events = []
    class DB:
        def __init__(self, url): pass
        def check_ready(self, deep): db_events.append(('check', deep))
        def close(self): db_events.append(('closed', True))
    monkeypatch.setattr(store, 'Database', DB)
    requests = []
    def respond(request):
        requests.append(request)
        name = 'selected' if available else 'another'
        data = {'models':[{'name':name+':latest'}]} if kind=='ollama' else {'data':[{'id':name}]}
        return httpx.Response(200, json=data)
    original = httpx.Client
    monkeypatch.setattr(store.httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(respond)))
    if available: store.check_dependencies(cfg)
    else:
        with pytest.raises(ValueError): store.check_dependencies(cfg)
    assert db_events == [('check',True),('closed',True)]
    assert len(requests)==1 and requests[0].method=='GET'
    assert requests[0].url.host=='127.0.0.1' and requests[0].url.port==8101
    assert requests[0].url.path==('/api/tags' if kind=='ollama' else '/v1/models')
    assert 'X-Project-Key' not in requests[0].headers
