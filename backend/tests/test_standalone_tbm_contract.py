import copy
import hashlib

import pytest
from sqlalchemy.dialects.mysql import dialect

from app import standalone_tbm_contract as contract
from app.schema_contract import declared_table


def shapes():
    return [declared_table(t, dialect()) for t in contract.declarations().tables.values()]


def test_mysql_longtext_datetime_precision_and_required_unique_are_explicit():
    tables = {t['name']: t for t in shapes()}
    revision = tables['tbm_mvp_revisions']
    assert revision['columns'][-1] == {'name':'snapshot','type':'LONGTEXT','nullable':False}
    assert revision['unique_constraints'] == [['request_id']]
    state = tables['tbm_mvp_document_state']
    assert state['columns'][1] == {'name':'created_at','type':'DATETIME(6)','nullable':True}
    contract.verify_shapes(shapes(), shapes())


@pytest.mark.parametrize('drift', ['missing_table','extra_table','length','text_type',
                                  'precision','nullability','pk_order','unique','foreign_key'])
def test_storage_drift_is_rejected_without_modifying_input(drift):
    expected = shapes()
    actual = copy.deepcopy(expected)
    by_name = {t['name']:t for t in actual}
    rev = by_name['tbm_mvp_revisions']
    if drift == 'missing_table':actual.pop()
    elif drift == 'extra_table':actual.append({**actual[0], 'name':'unexpected'})
    elif drift == 'length':rev['columns'][0]['type']='VARCHAR(35)'
    elif drift == 'text_type':rev['columns'][-1]['type']='TEXT'
    elif drift == 'precision':by_name['tbm_mvp_document_state']['columns'][1]['type']='DATETIME'
    elif drift == 'nullability':rev['columns'][-1]['nullable']=True
    elif drift == 'pk_order':rev['primary_key'].reverse()
    elif drift == 'unique':rev['unique_constraints']=[]
    else:rev['foreign_keys']=[{'columns':['id'],'table':'unexpected','referred_columns':['id']}]
    before=copy.deepcopy(actual)
    with pytest.raises(RuntimeError):contract.verify_shapes(actual,expected)
    assert actual == before


def test_source_check_never_executes_app_and_rejects_changed_schema(monkeypatch):
    source='    metadata = MetaData()\n    original = True\n    metadata.create_all(engine)\n'
    fragment=source[:source.index('    metadata.create_all(engine)')]
    monkeypatch.setattr(contract,'SCHEMA_SOURCE_SHA256',hashlib.sha256(fragment.encode()).hexdigest())
    contract.verify_source(source)
    with pytest.raises(ValueError):contract.verify_source(source.replace('original = True','original = False'))


def test_non_mysql_database_is_rejected_before_inspection(monkeypatch):
    monkeypatch.setattr(contract,'verify_source',lambda source:None)
    class Connection:
        class dialect:
            name='sqlite'
    with pytest.raises(ValueError):contract.audit(Connection(),'not executed')


def test_cli_existing_output_is_preserved_before_connecting(tmp_path, capsys):
    from scripts.check_standalone_tbm_contract import main
    output=tmp_path/'prior';output.mkdir();(output/'evidence').write_text('keep')
    result=main(['--runtime-dir',str(tmp_path/'absent'),'--output-dir',str(output),
                 '--database-name','test','--mysql-user','test','--mysql-port','3307'])
    assert result==2 and (output/'evidence').read_text()=='keep'
    assert 'verified": false' in capsys.readouterr().out


def test_cli_error_hides_private_exception_details(tmp_path, monkeypatch, capsys):
    from scripts.check_standalone_tbm_contract import main
    from pathlib import Path
    def fail(*args,**kwargs):raise OSError('mysql://private-user:private-password@private-host')
    monkeypatch.setattr(Path,'read_text',fail)
    result=main(['--runtime-dir',str(tmp_path),'--output-dir',str(tmp_path/'new'),
                 '--database-name','test','--mysql-user','test','--mysql-port','3307'])
    output=capsys.readouterr().out
    assert result==2 and 'OSError' in output
    assert 'private-password' not in output and 'private-host' not in output
