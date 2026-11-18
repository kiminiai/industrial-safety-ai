import pytest
from sqlalchemy import select,func
from app.access_store import events,sessions
from scripts.check_funnel_order import verify
from test_access_api import access,PASSWORD


def accounts():
    return [dict(username=role,password=PASSWORD,role=role) for role in ('admin','worker','developer')]


def test_verifier_uses_developer_for_reads_and_worker_for_collection(access):
    client,store,*_=access
    @client.app.get('/service-release')
    def release():
        return {'running_backend_commit':'synthetic-test','frontend_build_id':'synthetic-ui'}
    result=verify(client,accounts())
    assert result['completed'] and result['measurement_reader_role']=='developer'
    assert result['events_saved']==15 and result['admin_denied_403'] and result['worker_denied_403']
    assert result['comparison_json_csv_verified'] and result['raw_events_unchanged']
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar()==15


def test_missing_developer_fails_before_creating_events(access):
    client,store,*_=access
    with pytest.raises(ValueError):verify(client,accounts()[:2])
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar()==0


def test_later_login_failure_logs_out_earlier_successes(access):
    client,store,*_=access
    broken=accounts();broken[-1]['password']='invalid-password'
    with store.engine.connect() as c:
        before=c.execute(select(func.count()).select_from(sessions).where(sessions.c.revoked==0)).scalar()
    with pytest.raises(AssertionError):verify(client,broken)
    with store.engine.connect() as c:
        # Existing fixture sessions remain; both sessions added by this failed run are revoked.
        remaining=c.execute(select(func.count()).select_from(sessions).where(sessions.c.revoked==0)).scalar()
    assert remaining==before
