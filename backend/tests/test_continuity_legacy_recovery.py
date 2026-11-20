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


def test_supervisor_recovers_legacy_and_current_workers_without_duplicate_launches(monkeypatch,tmp_path):
    import json
    cfg=config()
    cfg.update({key:'synthetic/'+key for key in ('backend','tbm','router_backend',
        'team_config','private_config','model_key_file')})
    cfg['output']=str(tmp_path)
    monkeypatch.setattr(service,'listening',lambda port:port==8040)
    monkeypatch.setattr(service,'healthy',lambda port,path:port==8040)
    launch=Mock(side_effect=lambda *args:SimpleNamespace(poll=lambda:None))
    monkeypatch.setattr(service,'launch',launch)
    class EndIsolatedRun(BaseException):pass
    cycles=[]
    def next_cycle(seconds):
        cycles.append(seconds)
        if len(cycles)==2:raise EndIsolatedRun()
    monkeypatch.setattr(service.time,'sleep',next_cycle)
    with pytest.raises(EndIsolatedRun):service.supervise(cfg)
    assert [call.args[1] for call in launch.call_args_list]==[
        'team-tbm-legacy','team-tbm-fixed','team-continuity-router']
    current=launch.call_args_list[1].args[2]
    assert current[-2:]==['--port','8047']
    status=json.loads((tmp_path/'team-continuity-status.json').read_text())
    assert status['status']=='preparing'
    assert status['api_restarted'] is False and status['model_restarted'] is False


def test_source_link_supervisor_reuses_gateway_and_preserves_explicit_legacy_paths(monkeypatch,tmp_path):
    cfg=config();cfg.update(tbm_port=8049,router_port=8050,frontend_from_api=True)
    cfg.update({key:'synthetic/'+key for key in ('backend','tbm','router_backend',
        'team_config','private_config','model_key_file','gateway_config')})
    cfg['output']=str(tmp_path)
    monkeypatch.setattr(service,'listening',lambda port:port in (8040,8043))
    monkeypatch.setattr(service,'healthy',lambda port,path:port==8040)
    launch=Mock(side_effect=lambda *args:SimpleNamespace(poll=lambda:None))
    monkeypatch.setattr(service,'launch',launch)
    class EndIsolatedRun(BaseException):pass
    def stop_after_cycle(seconds):raise EndIsolatedRun()
    monkeypatch.setattr(service.time,'sleep',stop_after_cycle)
    with pytest.raises(EndIsolatedRun):service.supervise(cfg)
    assert [call.args[1] for call in launch.call_args_list]==[
        'team-tbm-legacy','team-tbm-fixed','team-continuity-router']
    assert launch.call_args_list[0].args[2][-2:]==['--port','8041']
    assert launch.call_args_list[1].args[2][-2:]==['--port','8049']
    router=launch.call_args_list[2].args[2]
    assert router[router.index('--api-target')+1]=='http://127.0.0.1:8043'
    assert router[router.index('--tbm-target')+1]=='http://127.0.0.1:8049'
    assert '--frontend-from-api' in router
