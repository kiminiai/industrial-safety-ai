"""Runner orchestration tests mock Docker; never count these as engine tests."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import subprocess
import pytest


def load_runner():
    path=Path(__file__).resolve().parents[1]/'scripts/run_mysql_tests.py'
    spec=importlib.util.spec_from_file_location('test_mysql_runner_module',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_docker_absent_is_failure(monkeypatch,capsys):
    runner=load_runner()
    monkeypatch.setattr(runner.shutil,'which',lambda _:None)
    assert runner.main()==2
    assert 'NOT RUN' in capsys.readouterr().out


def test_isolated_project_no_production_url_and_cleanup(monkeypatch):
    runner=load_runner();calls=[]
    monkeypatch.setenv('TEST_MYSQL_URL','mysql+pymysql://real:secret@production/db')
    monkeypatch.setattr(runner.shutil,'which',lambda _:'/usr/bin/docker')
    def run(command,**kwargs):
        calls.append((command,kwargs));return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runner.subprocess,'run',run)
    assert runner.main()==0
    assert len(calls)==2
    up,down=calls
    assert up[0][3].startswith('risk_backend_test_') and up[0][:6]==down[0][:6]
    assert up[0][-2:]==['--exit-code-from','tests']
    assert down[0][-3:]==['down','--volumes','--remove-orphans']
    assert up[1]['env']['RISK_TEST_PASSWORD'] != up[1]['env']['RISK_TEST_ROOT_PASSWORD']
    assert len(up[1]['env']['RISK_TEST_PASSWORD'])==48
    assert 'secret' not in str(up[0])
    assert up[1]['check'] is False


@pytest.mark.parametrize('outcome',[17,'timeout','interrupt','oserror'])
def test_failure_is_not_success_and_cleanup_runs(monkeypatch,outcome):
    runner=load_runner();calls=[]
    monkeypatch.setattr(runner.shutil,'which',lambda _:'docker')
    def run(command,**kwargs):
        calls.append(command)
        if len(calls)==1:
            if outcome=='timeout':raise subprocess.TimeoutExpired(command,1)
            if outcome=='interrupt':raise KeyboardInterrupt()
            if outcome=='oserror':raise OSError('synthetic')
            return SimpleNamespace(returncode=outcome)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runner.subprocess,'run',run)
    assert runner.main()!=0 and len(calls)==2


def test_cleanup_failure_not_silent_success(monkeypatch):
    runner=load_runner();codes=iter([0,9])
    monkeypatch.setattr(runner.shutil,'which',lambda _:'docker')
    monkeypatch.setattr(runner.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=next(codes)))
    assert runner.main()!=0


def test_compose_is_synthetic_ephemeral_and_no_host_ports():
    root=Path(__file__).resolve().parents[1]
    text=(root/'compose.mysql-test.yaml').read_text()
    assert 'ports:' not in text and 'volumes:' not in text
    assert 'MYSQL_DATABASE: risk_test_ci' in text
    assert 'MYSQL_TEST_ALLOW_RESET: disposable_test_only' in text
    assert '@mysql/risk_test_ci?charset=utf8mb4' in text
    assert 'internal: true' in text
    assert '- /var/lib/mysql' in text
    assert '- /tmp:rw,noexec,nosuid,size=256m' in text
    assert (root/'Dockerfile.test.dockerignore').exists()
    assert 'USER 65532:65532' in (root/'Dockerfile.test').read_text()
