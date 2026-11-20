from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from scripts import team_continuity as service


def config():
    return {'tbm_port':8047,'router_port':8046,'legacy_tbm':{
        key:'synthetic/'+key for key in ('backend','tbm','team_config','private_config','model_key_file')}}


@pytest.mark.parametrize('condition',['disabled','listening','starting','dependency_down'])
def test_recovery_does_not_replace_or_duplicate_worker(monkeypatch,condition):
    cfg=config();state={}
    if condition=='disabled':cfg.pop('legacy_tbm')
    if condition=='starting':state['team-tbm-legacy']=SimpleNamespace(poll=lambda:None)
    monkeypatch.setattr(service,'listening',lambda port:condition=='listening')
    monkeypatch.setattr(service,'healthy',lambda port,path:condition!='dependency_down')
    launch=Mock();monkeypatch.setattr(service,'launch',launch)
    service.recover_legacy_tbm(cfg,state)
    launch.assert_not_called()


@pytest.mark.parametrize('previous_process',[False,True])
def test_missing_worker_uses_explicit_legacy_paths(monkeypatch,previous_process):
    cfg=config();state={}
    if previous_process:state['team-tbm-legacy']=SimpleNamespace(poll=lambda:1)
    monkeypatch.setattr(service,'listening',lambda port:False)
    monkeypatch.setattr(service,'healthy',lambda port,path:port==8040)
    launch=Mock(return_value=object());monkeypatch.setattr(service,'launch',launch)
    service.recover_legacy_tbm(cfg,state)
    args=launch.call_args.args
    assert args[1]=='team-tbm-legacy'
    assert args[2][-2:]==['--port','8041']
    assert args[2][args[2].index('--backend')+1]=='synthetic/backend'
    assert args[2][args[2].index('--private-config')+1]=='synthetic/private_config'
    assert args[3]=='synthetic/backend'
    assert state['team-tbm-legacy'] is launch.return_value


@pytest.mark.parametrize('invalid',['topology','missing_path','wrong_shape'])
def test_unreviewed_recovery_config_rejected(invalid):
    cfg=config()
    if invalid=='topology':cfg['router_port']=8042
    elif invalid=='missing_path':cfg['legacy_tbm'].pop('private_config')
    else:cfg['legacy_tbm']=True
    with pytest.raises(ValueError):service.recover_legacy_tbm(cfg,{})
