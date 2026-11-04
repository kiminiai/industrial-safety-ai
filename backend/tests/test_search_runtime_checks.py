"""Runtime-check boundary tests; the fixture retriever is explicitly synthetic."""
import json
import pytest
from test_analysis_handoff import handoff, make
from app.verify_search import verify_search, main
from app.analysis_search import AnalysisBM25Search
from app.integrations import DisabledSearch


def test_smoke_does_not_label_or_write(handoff):
    repo = handoff[0]; provider = make(handoff)
    before = repo.summary()
    report = verify_search(repo, provider, '가상', 1)
    assert report['status'] == 'runtime_smoke_passed'
    assert report['storage'] == 'sqlite_offline_test'
    assert report['quality_evaluation'] == 'not_performed'
    assert report['ranking_preserved'] and report['references_verified']
    assert '가상' not in json.dumps(report, ensure_ascii=False)
    assert repo.summary() == before


def test_empty_results_are_valid_not_successful_relevance(handoff):
    result = verify_search(handoff[0], make(handoff), '검색결과없음')
    assert result['returned_count'] == 0 and result['state'] == 'no_results'
    assert result['quality_evaluation'] == 'not_performed'


def test_disabled_search_never_passes(handoff):
    with pytest.raises(ValueError): verify_search(handoff[0], DisabledSearch(), 'x')


def test_cli_fails_without_mysql_and_does_not_expose_secrets(monkeypatch, capsys):
    for key in ('DATABASE_URL', 'MYSQL_HOST', 'MYSQL_DATABASE', 'MYSQL_USER', 'MYSQL_PASSWORD'):
        monkeypatch.delenv(key, raising=False)
    assert main(['--query', 'private work text']) == 2
    text = capsys.readouterr().out
    assert 'private work text' not in text
    assert json.loads(text)['writes_requested'] is False


def test_cli_rejects_sqlite_runtime(monkeypatch, capsys):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///must-not-be-created.sqlite3')
    assert main(['--query', 'x']) == 2
    assert json.loads(capsys.readouterr().out)['storage_expected'] == 'mysql'


def test_from_paths_uses_one_snapshot(handoff, tmp_path, monkeypatch):
    import app.analysis_search as mod
    from test_analysis_handoff import FixtureRetriever
    class Module:
        BM25Retriever = FixtureRetriever
        def load_documents(self, path):
            raise AssertionError('A second file read must not occur')
    monkeypatch.setattr(mod, 'load_analysis_module', lambda root: Module())
    path = tmp_path/'docs.jsonl'
    path.write_text('\n'.join(json.dumps(x, ensure_ascii=False) for x in handoff[1]), encoding='utf-8')
    provider = AnalysisBM25Search.from_paths(handoff[0], analysis_root=tmp_path,
        data_path=path, source_sha256=handoff[2])
    assert len(provider.search('가상', 1)) == 1
