from datetime import date, datetime
from decimal import Decimal
import json

import pytest
from sqlalchemy import MetaData, Table, Column, Integer, String, create_engine, select

from scripts.rehearse_complete_mysql_restore import checked_name, hashes, pack, unpack, restore_new, verify_schema_copy


@pytest.mark.parametrize('value',[None,0,True,1.25,'한글\n문자',b'\x00\xff',date(2026,11,18),
    datetime(2026,11,18,20,30),Decimal('12.300'),{'type':'datetime','value':'a user JSON object'},[1,2]])
def test_private_backup_round_trip_preserves_cell_types(value):
    result=unpack(json.loads(json.dumps(pack(value))))
    assert type(result) is type(value) and result == value


def test_multiset_hash_retains_duplicate_rows_and_ignores_row_order():
    a={'value':'합성'};b={'value':'other'}
    assert hashes([a,b,a]) == hashes([b,a,a])
    assert hashes([a,b,a]) != hashes([b,a])


@pytest.mark.parametrize('name',['production','risk_restore_all_1234_1','risk_restore_all_abcdef0123456789_1;DROP DATABASE x'])
def test_target_name_rejects_active_or_unreviewed_identifiers(name):
    with pytest.raises(ValueError):checked_name(name,{'production'})


def test_existing_target_never_gets_reset_and_session_revocation_is_clone_only(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'clone.sqlite'))
    metadata=MetaData()
    sessions=Table('service_sessions',metadata,Column('id',Integer,primary_key=True),Column('revoked',Integer),Column('text',String))
    rows={'service_sessions':[{'id':1,'revoked':0,'text':'합성'}]}
    report=restore_new(engine,metadata,rows,True)
    assert report['all_row_hashes_match'] and rows['service_sessions'][0]['revoked']==0
    with engine.connect() as c:assert c.execute(select(sessions.c.revoked)).scalar()==1
    with pytest.raises(ValueError,match='no tables'):restore_new(engine,metadata,rows,True)
    engine.dispose()


def test_schema_comparison_rejects_different_keys_or_columns(tmp_path):
    source=create_engine('sqlite:///'+str(tmp_path/'source.sqlite'))
    target=create_engine('sqlite:///'+str(tmp_path/'target.sqlite'))
    left=MetaData();right=MetaData()
    Table('items',left,Column('id',Integer,primary_key=True),Column('name',String))
    Table('items',right,Column('id',Integer,primary_key=True))
    left.create_all(source);right.create_all(target)
    with pytest.raises(ValueError,match='columns'):verify_schema_copy(source,target)
    source.dispose();target.dispose()
