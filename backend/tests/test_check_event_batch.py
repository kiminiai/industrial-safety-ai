import pytest
from threading import Lock
from sqlalchemy import select,func
from app.access_store import events,sessions
from scripts.check_event_batch import verify
from test_access_api import access,PASSWORD


def accounts():
    return [dict(username=r,password=PASSWORD,role=r) for r in ('admin','worker','developer')]


def test_full_authenticated_batch_verification(access):
    client,store,*_=access
    # SQLite/TestClient is a serial contract fixture. Real MySQL concurrency is
    # verified separately by running the unchanged verifier over team HTTPS.
    class SerialFixture:
        lock=Lock()
        def post(self,*args,**kwargs):
            with self.lock:return client.post(*args,**kwargs)
        def get(self,*args,**kwargs):
            with self.lock:return client.get(*args,**kwargs)
    result=verify(SerialFixture(),accounts())
    assert result['completed'] and result['new_rows']==2 and result['duplicate_deliveries']==6
    assert result['admin_worker_read_denied'] and result['invalid_batch_no_partial_write']
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar()==2


def test_missing_developer_rejected_before_events(access):
    client,store,*_=access
    with pytest.raises(ValueError):verify(client,accounts()[:2])
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar()==0


def test_login_failure_revokes_created_sessions(access):
    client,store,*_=access
    data=accounts();data[-1]['password']='invalid-password'
    with store.engine.connect() as c:
        before=c.execute(select(func.count()).select_from(sessions).where(sessions.c.revoked==0)).scalar()
    with pytest.raises(AssertionError):verify(client,data)
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(sessions).where(sessions.c.revoked==0)).scalar()==before
        assert c.execute(select(func.count()).select_from(events)).scalar()==0
