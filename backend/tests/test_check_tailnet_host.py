import copy
import json
import subprocess
import pytest
from scripts import check_tailnet_host as host

ORIGIN = 'https://synthetic-host.test-tailnet.ts.net'


def fixture_responses():
    return {
        ('status', '--json'): {'BackendState':'Running', 'Self':{
            'DNSName':'synthetic-host.test-tailnet.ts.net.'}, 'User':{'1':{'LoginName':'private@example.test'}}},
        ('debug', 'prefs'): {'ShieldsUp':False},
        ('serve', 'status', '--json'): {'TCP':{'443':{'HTTPS':True}}, 'Web':{
            'synthetic-host.test-tailnet.ts.net:443':{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8040'}}}}},
    }


@pytest.mark.parametrize('fault,expected',[
    ('none', None), ('blocked', 'tailnet_incoming'), ('missing_shields', 'tailnet_incoming'),
    ('offline', 'tailnet_running'), ('different_host', 'tailnet_host_identity'),
    ('wrong_port', 'tailnet_https_mapping'), ('https_off', 'tailnet_https_mapping'),
    ('funnel', 'tailnet_private_serve'), ('invalid_funnel', 'tailnet_private_serve'),
])
def test_detects_real_host_failures_without_mutation_or_private_output(fault, expected):
    data=fixture_responses()
    status=data[('status','--json')];prefs=data[('debug','prefs')];serve=data[('serve','status','--json')]
    if fault=='blocked':prefs['ShieldsUp']=True
    if fault=='missing_shields':prefs.clear()
    if fault=='offline':status['BackendState']='Stopped'
    if fault=='different_host':status['Self']['DNSName']='other.test-tailnet.ts.net.'
    if fault=='wrong_port':serve['Web']['synthetic-host.test-tailnet.ts.net:443']['Handlers']['/']['Proxy']='http://127.0.0.1:9999'
    if fault=='https_off':serve['TCP']['443']['HTTPS']=False
    if fault=='funnel':serve['AllowFunnel']={'synthetic-host.test-tailnet.ts.net:443':True}
    if fault=='invalid_funnel':serve['AllowFunnel']={'host':'false'}
    before=copy.deepcopy(data);calls=[]
    def reader(args):
        calls.append(tuple(args));return data[tuple(args)]
    result=host.inspect_host(ORIGIN,8040,reader=reader)
    assert calls==list(data) and data==before
    assert set(result)==set(host.CHECKS)
    if expected:assert result[expected]!='ok'
    else:assert set(result.values())=={'ok'}
    assert 'private@example.test' not in json.dumps(result) and 'synthetic-host' not in json.dumps(result)


@pytest.mark.parametrize('error',[OSError('private-detail'),subprocess.TimeoutExpired('private-cli',10),ValueError('private-detail')])
def test_unavailable_cli_fails_closed_and_redacts_details(error):
    def reader(args):raise error
    assert set(host.inspect_host(ORIGIN,8040,reader=reader).values())=={'unavailable'}


def test_cli_uses_only_bounded_read_commands(monkeypatch):
    calls=[]
    monkeypatch.setattr(host.shutil,'which',lambda name:'synthetic-tailscale')
    def run(command,**kwargs):
        calls.append((command,kwargs));return subprocess.CompletedProcess(command,0,b'{}',b'')
    monkeypatch.setattr(host.subprocess,'run',run)
    host.inspect_host(ORIGIN,8040)
    assert [command[1:] for command,_ in calls]==[['status','--json'],['debug','prefs'],['serve','status','--json']]
    assert all(options['timeout']==10 and options['check'] and options['capture_output'] for _,options in calls)


@pytest.mark.parametrize('origin,port', [('http://host.ts.net',8040),(ORIGIN,True),(ORIGIN,443),('https://host.ts.net/path',8040)])
def test_invalid_config_does_not_run_cli(origin,port):
    def reader(args):pytest.fail('Invalid configuration must not run CLI')
    with pytest.raises(ValueError):host.inspect_host(origin,port,reader=reader)
