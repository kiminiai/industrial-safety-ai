import hashlib,json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from scripts import tbm_startup,start_team_store,start_local_stack
from test_team_store_start import installation


@pytest.fixture
def configured(tmp_path,monkeypatch):
    checkout=tmp_path/'checkout'/'tbm';checkout.mkdir(parents=True)
    (checkout/'run-integrated.py').write_text('synthetic not executed')
    secret=tmp_path/'private.json';secret.write_text('{}')
    key=tmp_path/'key.txt';key.write_text('synthetic-model-key-not-real')
    exe=tmp_path/'llama-server.exe';exe.write_bytes(b'synthetic not executable')
    shards=[]
    for i in (1,2):
        p=tmp_path/f'model-{i:05d}-of-00002.gguf';p.write_bytes(f'synthetic shard {i}'.encode())
        shards.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    data={'checkout_path':str(checkout),'checkout_commit':'a'*40,'private_config_file':str(secret),
        'model_key_file':str(key),'model_executable':str(exe),'model_files':shards,
        'model_alias':'synthetic-local-model','model_context_size':8192,'model_threads':4,'model_jinja':True,
        'expected_education_prompt':'synthetic-education','expected_intake_prompt':'synthetic-intake'}
    from app import release
    monkeypatch.setattr(release,'checkout_commit',lambda path:'a'*40)
    return data


def test_cold_model_checks_every_shard_then_binds_only_loopback(configured,tmp_path,monkeypatch):
    cfg=tbm_startup.reviewed_config(configured,tmp_path);launched=[];waited=[]
    monkeypatch.setattr(tbm_startup,'model_ready',lambda c:True)
    tbm_startup.ensure_model(cfg,tmp_path,lambda *a:launched.append(a) or object(),lambda port:False,
        lambda name,probe,child:waited.append(probe()))
    assert len(launched)==1 and waited==[True]
    cmd=launched[0][1]
    assert cmd[cmd.index('--host')+1]=='127.0.0.1' and cmd[cmd.index('--port')+1]=='8054'
    assert '--jinja' in cmd and '--api-key' not in cmd
    Path(cfg.model_files[1].path).write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):
        tbm_startup.ensure_model(cfg,tmp_path,lambda *a:pytest.fail('No partial model launch'),lambda port:False,lambda *a:None)


def test_live_model_is_not_replaced_and_partial_shards_or_dirty_code_fail(configured,tmp_path,monkeypatch):
    cfg=tbm_startup.reviewed_config(configured,tmp_path)
    monkeypatch.setattr(tbm_startup,'model_ready',lambda c:True)
    tbm_startup.ensure_model(cfg,tmp_path,lambda *a:pytest.fail('Live model preserved'),lambda port:True,
        lambda name,probe,child:probe())
    with pytest.raises(ValueError,match='shards'):
        tbm_startup.reviewed_config({**configured,'model_files':configured['model_files'][:1]},tmp_path)
    with pytest.raises(ValueError,match='reviewed clean commit'):
        tbm_startup.reviewed_config({**configured,'checkout_commit':'b'*40},tmp_path)


def test_model_probe_uses_local_private_key_and_readiness_failure_is_not_success(configured,tmp_path,monkeypatch):
    cfg=tbm_startup.reviewed_config(configured,tmp_path);client=httpx.Client
    def respond(req):
        assert str(req.url)=='http://127.0.0.1:8054/v1/models'
        assert req.headers['Authorization']=='Bearer synthetic-model-key-not-real'
        return httpx.Response(503,json={'error':'loading'})
    monkeypatch.setattr(httpx,'Client',lambda **kw:client(**kw,transport=httpx.MockTransport(respond)))
    assert tbm_startup.model_ready(cfg) is False


@pytest.mark.parametrize('integrated',[True,False])
def test_gateway_probe_rejects_legacy_or_wrong_tbm_contract(configured,tmp_path,monkeypatch,integrated):
    cfg=tbm_startup.reviewed_config(configured,tmp_path);client=httpx.Client
    status={'database':'mysql','model':cfg.model_alias,'education_prompt_version':cfg.expected_education_prompt,
        'intake_prompt_version':cfg.expected_intake_prompt if integrated else 'wrong'}
    monkeypatch.setattr(httpx,'Client',lambda **kw:client(**kw,transport=httpx.MockTransport(lambda req:httpx.Response(200,json=status))))
    if integrated:assert tbm_startup.check_gateway(cfg) is True
    else:
        with pytest.raises(ValueError,match='leave it running'):tbm_startup.check_gateway(cfg)


def test_starter_cold_gateway_selects_reviewed_integration_without_building_frontend(installation,monkeypatch):
    runtime,frontend=installation;paths=json.loads((runtime/'runtime-paths.json').read_text())
    paths.update(backend_python='synthetic-python',tbm_integration={'synthetic':'only'})
    (runtime/'runtime-paths.json').write_text(json.dumps(paths))
    cfg=SimpleNamespace(checkout_path=str(runtime/'tbm'),private_config_file=str(runtime/'private'),model_key_file=str(runtime/'key'))
    monkeypatch.setattr(tbm_startup,'reviewed_config',lambda *a:cfg)
    calls=[];monkeypatch.setattr(tbm_startup,'ensure_model',lambda *a:calls.append('model'))
    monkeypatch.setattr(tbm_startup,'check_gateway',lambda *a:calls.append('gateway') or True)
    live=set();monkeypatch.setattr(start_local_stack,'listening',lambda port:port!=8040 or port in live)
    launched=[]
    def popen(command,**kw):
        launched.append(command);live.add(8040);return SimpleNamespace(pid=12345)
    monkeypatch.setattr(start_team_store.subprocess,'Popen',popen)
    client=httpx.Client
    def respond(req):
        if req.url.path=='/api/v1/capabilities':return httpx.Response(200,json={'backend_commit':'a'*40,'storage':'mysql','search_connected':False})
        return httpx.Response(403,json={'error':{'code':'TEAM_ACCESS_DENIED'}},headers={'X-Team-Request-ID':'synthetic'})
    monkeypatch.setattr(httpx,'Client',lambda **kw:client(**kw,transport=httpx.MockTransport(respond)))
    start_team_store.start(runtime)
    assert len(launched)==1 and 'run-integrated.py' in launched[0][3]
    assert 'scripts.team_gateway' not in launched[0] and calls==['model','gateway']
    assert (frontend/'dist/index.html').read_text()=='unchanged test frontend'


def test_stale_main_api_does_not_start_auxiliary_models(installation,monkeypatch):
    runtime,_=installation;paths=json.loads((runtime/'runtime-paths.json').read_text())
    paths['tbm_integration']={'synthetic':'only'}
    (runtime/'runtime-paths.json').write_text(json.dumps(paths))
    monkeypatch.setattr(tbm_startup,'reviewed_config',lambda *a:pytest.fail('Main API must be verified first'))
    client=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:client(**kw,transport=httpx.MockTransport(lambda req:
        httpx.Response(200,json={'backend_commit':'b'*40,'storage':'mysql','search_connected':False}))))
    with pytest.raises(RuntimeError,match='another backend version'):start_team_store.start(runtime)
