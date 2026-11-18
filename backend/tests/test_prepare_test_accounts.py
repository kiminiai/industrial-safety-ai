import json
import pytest
from sqlalchemy import select,func
from app.access_store import AccessStore,users
from scripts.prepare_test_accounts import prepare


@pytest.fixture
def store(tmp_path):
    s=AccessStore('sqlite:///'+str(tmp_path/'accounts.sqlite'),test=True);s.initialize()
    yield s
    s.engine.dispose()


def test_dry_run_and_atomic_worker_accounts(store,tmp_path):
    destination=tmp_path/'private.json'
    plan=prepare(store,destination,test_date='2026-11-19')
    assert not plan['applied'] and not destination.exists()
    result=prepare(store,destination,test_date='2026-11-19',apply=True)
    private=json.loads(destination.read_text(encoding='utf-8'))
    assert result['count']==4 and destination.with_suffix('.before.json').exists()
    for account in private['accounts']:
        token=store.login(account['username'],account['password'])['access_token']
        assert store.authenticate('Bearer '+token)['role']=='worker'
        assert account['password'] not in json.dumps(result)
    before=destination.read_bytes()
    with pytest.raises(ValueError):prepare(store,destination,test_date='2026-11-19',apply=True)
    assert destination.read_bytes()==before
    with pytest.raises(ValueError):prepare(store,tmp_path/'other.json',test_date='2026-11-19',apply=True)
    with store.engine.connect() as c:assert c.execute(select(func.count()).select_from(users)).scalar()==4


@pytest.mark.parametrize('count',[0,8,True,-1])
def test_invalid_count_has_no_writes(store,tmp_path,count):
    with pytest.raises(ValueError):prepare(store,tmp_path/'private.json',test_date='2026-11-19',count=count,apply=True)
    with store.engine.connect() as c:assert c.execute(select(func.count()).select_from(users)).scalar()==0


def test_git_destination_rejected(store,tmp_path):
    repo=tmp_path/'repo';repo.mkdir();(repo/'.git').mkdir()
    with pytest.raises(ValueError):prepare(store,repo/'private.json',test_date='2026-11-19',apply=True)
