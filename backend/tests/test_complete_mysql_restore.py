from datetime import date, datetime
from decimal import Decimal
import json

import pytest
from sqlalchemy import MetaData, Table, Column, Integer, String, create_engine, select

from scripts.rehearse_complete_mysql_restore import checked_name, hashes, pack, unpack, restore_new, verify_schema_copy, service_databases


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


CONFIG = {'mysql_database':'risk_business', 'mysql_port':13306}
PRIVATE = {'auth_database_url':'mysql+pymysql://test:synthetic@127.0.0.1:13306/risk_login'}


def test_main_only_installation_restores_both_active_databases_without_inventing_tbm():
    existing={'risk_business','risk_login','mysql','sys','unrelated','risk_restore_all_1234567890abcdef_1'}
    assert service_databases(CONFIG,PRIVATE,{},existing)==['risk_business','risk_login']


def test_integrated_store_retains_all_five_reviewed_databases():
    private=dict(PRIVATE,auth_database_url=PRIVATE['auth_database_url'].replace('/risk_login','/risk_login_20261116'))
    existing={'risk_business','risk_login_20261116','risk_main_access_1116',
              'tbm_reference_mvp_1116','tbm_reference_soak_1116_100','mysql','unrelated'}
    result=service_databases(CONFIG,private,{'tbm_integration':{'checkout_path':'reviewed'}},existing)
    assert set(result)==existing-{'mysql','unrelated'} and len(result)==5


def test_existing_optional_tbm_is_preserved_even_if_launcher_not_configured():
    existing={'risk_business','risk_login','tbm_reference_mvp_1116'}
    assert set(service_databases(CONFIG,PRIVATE,{},existing))==existing


@pytest.mark.parametrize('missing',['risk_business','risk_login','tbm_reference_mvp_1116'])
def test_missing_active_component_never_silently_produces_partial_success(missing):
    existing={'risk_business','risk_login','tbm_reference_mvp_1116'}-{missing}
    with pytest.raises(ValueError,match='required service'):
        service_databases(CONFIG,PRIVATE,{'tbm_integration':{'checkout_path':'reviewed'}},existing)


@pytest.mark.parametrize('name',['mysql','MYSQL','sys','performance_schema','information_schema',
                                 'risk_restore_all_abcdef0123456789_1','unsafe;DROP DATABASE risk_login'])
def test_runtime_cannot_select_system_or_rehearsal_databases(name):
    with pytest.raises(ValueError,match='configured service'):
        service_databases(dict(CONFIG,mysql_database=name),PRIVATE,{}, {'risk_login',name})


@pytest.mark.parametrize('url',[
    'mysql+pymysql://test:synthetic@remote:13306/risk_login',
    'mysql+pymysql://test:synthetic@127.0.0.1:3307/risk_login',
    'sqlite:///risk_login',
    'mysql+pymysql://test:synthetic@127.0.0.1:13306/risk_login?unix_socket=/tmp/elsewhere'])
def test_same_database_name_at_another_endpoint_is_not_treated_as_local(url):
    with pytest.raises(ValueError,match='same local'):
        service_databases(CONFIG,{'auth_database_url':url},{},{'risk_business','risk_login'})
