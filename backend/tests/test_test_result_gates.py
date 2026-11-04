"""JUnit result gates are not live-engine tests themselves."""
import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET
import pytest


def verifier():
    path=Path(__file__).resolve().parents[1]/'scripts/verify_backend.py'
    spec=importlib.util.spec_from_file_location('verify_test_results',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def junit(path,count=8,problem=None,module='tests.test_mysql_live',duplicate=False):
    root=ET.Element('testsuites');suite=ET.SubElement(root,'testsuite')
    for i in range(count):
        case=ET.SubElement(suite,'testcase',classname=module,name='test_0' if duplicate else f'test_{i}')
        if i==0 and problem: ET.SubElement(case,problem)
    ET.ElementTree(root).write(path)


def test_eight_real_cases_required(tmp_path):
    path=tmp_path/'report.xml';junit(path)
    assert verifier().mysql_report_passed(path)


@pytest.mark.parametrize('kwargs',[
    {'count':0},{'count':7},{'problem':'skipped'},{'problem':'failure'},
    {'problem':'error'},{'module':'tests.test_mysql_test_runner'}, {'duplicate':True},
])
def test_missing_skipped_mocked_or_duplicate_not_pass(tmp_path,kwargs):
    path=tmp_path/'report.xml';junit(path,**kwargs)
    assert not verifier().mysql_report_passed(path)


def test_missing_or_invalid_report_not_pass(tmp_path):
    path=tmp_path/'report.xml'
    assert not verifier().mysql_report_passed(path)
    path.write_text('not an XML test report')
    assert not verifier().mysql_report_passed(path)


def test_mysql_requires_url_and_explicit_disposable_reset(monkeypatch):
    v=verifier()
    monkeypatch.delenv('TEST_MYSQL_URL',raising=False)
    with pytest.raises(SystemExit):v.main(['--mysql'])
    monkeypatch.setenv('TEST_MYSQL_URL','mysql+pymysql://u:p@mysql/risk_test_ci')
    monkeypatch.delenv('MYSQL_TEST_ALLOW_RESET',raising=False)
    with pytest.raises(SystemExit):v.main(['--mysql'])


def test_offline_runner_never_selects_mysql(monkeypatch):
    v=verifier();calls=[]
    monkeypatch.setenv('TEST_MYSQL_URL','mysql+pymysql://u:p@production/risk_test_db')
    monkeypatch.setattr(v.subprocess,'call',lambda cmd,**kw:(calls.append(cmd),0)[1])
    assert v.main([])==0
    assert calls[0][-2:]==['-m','not mysql']


@pytest.mark.parametrize('good',[True,False])
def test_zero_exit_without_valid_engine_report_still_fails(monkeypatch,good):
    v=verifier()
    monkeypatch.setenv('TEST_MYSQL_URL','mysql+pymysql://u:p@mysql/risk_test_ci')
    monkeypatch.setenv('MYSQL_TEST_ALLOW_RESET','disposable_test_only')
    def call(cmd,**kwargs):
        path=Path(cmd[cmd.index('--junitxml')+1]);junit(path,problem=None if good else 'skipped');return 0
    monkeypatch.setattr(v.subprocess,'call',call)
    assert v.main(['--mysql'])==(0 if good else 2)
