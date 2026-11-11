import json

from app.db import Database
from scripts.store import Settings, initialize_config, main
from scripts.store_demo import prepare, sample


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
