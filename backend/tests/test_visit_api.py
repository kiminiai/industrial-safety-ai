from sqlalchemy import select,func
from app.access_store import visits
from test_access_api import access,auth


def payload(**changes):
    return dict(visit_id='synthetic-visit-1',page_id='assessment',step_id='work',revision=1,
                elapsed_ms=10000,active_ms=4000,outcome='open')|changes


def put(access,who='worker',**changes):
    client,store,admin,worker,other,tokens=access
    return client.put('/api/v1/telemetry/visits',headers=auth(tokens,who),json=payload(**changes))


def test_cumulative_updates_and_retries_do_not_double_count(access):
    client,store,admin,worker,other,tokens=access
    assert put(access).status_code==200
    assert put(access).json()['duplicate'] is True
    assert put(access,revision=2,elapsed_ms=20000,active_ms=7000,outcome='navigated').status_code==200
    assert put(access,revision=2,elapsed_ms=20000,active_ms=7000,outcome='navigated').json()['duplicate'] is True
    stamp=int(store.clock())
    summary=client.get('/api/v1/admin/telemetry/summary',params={'from_ts':stamp-100,'to_ts':stamp+100},headers=auth(tokens,'developer')).json()
    assert summary['items']==[dict(page_id='assessment',step_id='work',outcome='navigated',visits=1,elapsed_ms=20000,active_ms=7000)]
    assert summary['automatic_dropout_inference'] is False


def test_conflicts_and_input_constraints(access):
    assert put(access).status_code==200
    for changes in [dict(active_ms=5000),dict(revision=2,elapsed_ms=9000),dict(revision=2,page_id='other')]:
        assert put(access,**changes).status_code==409
    for changes in [dict(active_ms=10001),dict(elapsed_ms=-1),dict(active_ms=True),dict(page_id='/assessment/123'),dict(elapsed_ms=86400001)]:
        assert put(access,**changes).status_code==422
    assert put(access,revision=2,outcome='completed').status_code==200
    assert put(access,revision=3).status_code==409


def test_identity_is_server_owned_and_workers_cannot_aggregate(access):
    client,store,admin,worker,other,tokens=access
    assert client.put('/api/v1/telemetry/visits',json=payload()).status_code==401
    assert client.put('/api/v1/telemetry/visits',headers=auth(tokens,'worker'),json=payload(user_id=other['user_id'])).status_code==422
    assert put(access).status_code==200
    assert put(access,who='other').status_code==200
    with store.engine.connect() as c:assert c.execute(select(func.count()).select_from(visits)).scalar()==2
    params={'from_ts':0,'to_ts':1}
    assert client.get('/api/v1/admin/telemetry/summary',params=params,headers=auth(tokens,'worker')).status_code==403
    assert client.get('/api/v1/admin/telemetry/summary',params=params,headers=auth(tokens)).status_code==403
    assert client.get('/api/v1/admin/telemetry/summary',params=params,headers=auth(tokens,'developer')).json()['items']==[]
    assert client.get('/api/v1/admin/telemetry/summary',params={'from_ts':1,'to_ts':1},headers=auth(tokens,'developer')).status_code==422
    assert client.get('/api/v1/admin/telemetry/summary',params={'from_ts':0,'to_ts':32*86400},headers=auth(tokens,'developer')).status_code==422
