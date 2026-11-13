import copy
import pytest
from sqlalchemy import select,func
from app.access_store import AccessStore,users,sessions,metadata
from app.access_backup import snapshot,restore_empty,digest


@pytest.fixture
def stores(tmp_path):
    source=AccessStore('sqlite:///'+str(tmp_path/'source.sqlite'),test=True);source.initialize()
    target=AccessStore('sqlite:///'+str(tmp_path/'target.sqlite'),test=True);target.initialize()
    source.create_user('synthetic','synthetic-password-only','합성','admin')
    token=source.login('synthetic','synthetic-password-only')['access_token']
    yield source,target,token
    source.engine.dispose();target.engine.dispose()


def checksum(data):
    data['sha256']=digest({k:v for k,v in data.items() if k!='sha256'});return data


def test_roundtrip_preserves_users_and_revokes_restored_sessions(stores):
    source,target,token=stores;data=snapshot(source)
    assert restore_empty(target,data)['sessions_revoked'] is True
    after=snapshot(target)
    for name,rows in data['tables'].items():
        if name!='service_sessions':assert after['tables'][name]==rows
    assert after['tables']['service_sessions'][0]['revoked']==1
    assert source.authenticate('Bearer '+token)['username']=='synthetic'
    with pytest.raises(Exception):target.authenticate('Bearer '+token)
    before=snapshot(target)
    with pytest.raises(ValueError,match='empty'):restore_empty(target,data)
    assert snapshot(target)==before


def test_source_target_and_corruption_are_rejected_without_changes(stores):
    source,target,token=stores;data=snapshot(source)
    with pytest.raises(ValueError,match='separate'):restore_empty(source,data)
    broken=copy.deepcopy(data);broken['tables']['service_users'][0]['display_name']='changed'
    with pytest.raises(ValueError,match='checksum'):restore_empty(target,broken)
    broken=copy.deepcopy(data);broken['tables']['unknown']=[];checksum(broken)
    with pytest.raises(ValueError,match='tables'):restore_empty(target,broken)
    assert all(not rows for rows in snapshot(target)['tables'].values())


def test_previous_six_table_v2_backup_restores_with_empty_input_drafts(stores):
    source,target,token=stores;data=snapshot(source)
    del data['tables']['service_tbm_input_drafts'];checksum(data)
    restore_empty(target,data)
    assert snapshot(target)['tables']['service_tbm_input_drafts']==[]


@pytest.mark.parametrize('kind',['columns','type','duplicate','foreign','role'])
def test_invalid_snapshot_is_rejected_before_insert(stores,kind):
    source,target,token=stores;data=snapshot(source);row=data['tables']['service_users'][0]
    if kind=='columns':row['unexpected']='x'
    elif kind=='type':row['active']=True
    elif kind=='duplicate':data['tables']['service_users'].append(dict(row))
    elif kind=='foreign':data['tables']['service_sessions'][0]['user_id']='missing'
    elif kind=='role':row['role']='root'
    checksum(data)
    with pytest.raises(ValueError):restore_empty(target,data)
    assert all(not rows for rows in snapshot(target)['tables'].values())
