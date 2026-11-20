import json
from pathlib import Path
import pytest
from scripts.check_startup_paths import check


@pytest.fixture
def runtime(tmp_path):
    front=tmp_path/'legacy';(front/'dist').mkdir(parents=True);(front/'dist/index.html').write_text('old')
    release=tmp_path/'release';release.mkdir();(release/'index.html').write_text('new')
    root=tmp_path/'runtime';(root/'team-continuity-1119').mkdir(parents=True)
    backend=Path(__file__).resolve().parents[1]
    def save(name,value):(root/name).write_text(json.dumps(value))
    save('store.json',{'frontend_path':str(front),'api_port':8002,'mysql_password':'synthetic-never-print'})
    save('runtime-paths.json',{'frontend_path':str(front),'backend_path':str(backend)})
    save('team-server.json',{'api_origin':'http://127.0.0.1:8002','frontend_dist':str(front/'dist')})
    save('release.json',{'api_origin':'http://127.0.0.1:8002','frontend_dist':str(release),'gateway_port':8043})
    save('team-continuity-1119/startup.json',{'backend':str(backend),'router_backend':str(backend),
         'gateway_config':str(root/'release.json'),'tbm_port':8048,'router_port':8044})
    return root


def test_separate_bootstrap_and_release_frontends_are_valid_and_unchanged(runtime):
    before={p:p.read_bytes() for p in runtime.rglob('*.json')}
    result=check(runtime)
    assert result['ready'] and not result['services_started'] and not result['runtime_changed']
    assert all(p.read_bytes()==data for p,data in before.items())
    assert 'synthetic-never-print' not in json.dumps(result)


@pytest.mark.parametrize('file,key,value,code',[
    ('runtime-paths.json','frontend_path','wrong','BOOTSTRAP_PATH_MISMATCH'),
    ('team-server.json','frontend_dist','wrong','BOOTSTRAP_PATH_MISMATCH'),
    ('release.json','api_origin','http://127.0.0.1:8003','RELEASE_API_MISMATCH'),
    ('release.json','frontend_dist','missing','RELEASE_FRONTEND_MISSING'),
    ('release.json','gateway_port',9999,'UNREVIEWED_TOPOLOGY'),
    ('team-continuity-1119/startup.json','router_backend','wrong','CONTINUITY_BACKEND_MISMATCH')])
def test_invalid_plan_rejected_without_writes(runtime,file,key,value,code):
    path=runtime/file;data=json.loads(path.read_text());data[key]=value;path.write_text(json.dumps(data))
    before={p:p.read_bytes() for p in runtime.rglob('*.json')}
    result=check(runtime)
    assert not result['ready'] and code in result['errors']
    assert all(p.read_bytes()==raw for p,raw in before.items())


def test_missing_configuration_is_not_ready(tmp_path):
    assert check(tmp_path)['errors']==['INVALID_OR_MISSING_CONFIGURATION']


@pytest.mark.parametrize('frontend_from_api',[False,True])
def test_source_link_rollout_preserves_bootstrap_paths_and_existing_gateway(runtime,frontend_from_api):
    path=runtime/'team-continuity-1119/startup.json'
    value=json.loads(path.read_text())
    value.update(tbm_port=8049,router_port=8050,frontend_from_api=frontend_from_api)
    path.write_text(json.dumps(value))
    before={p:p.read_bytes() for p in runtime.rglob('*.json')}
    result=check(runtime)
    assert result['ready'] is frontend_from_api
    assert result['checks']['reviewed_topology'] is frontend_from_api
    assert all(p.read_bytes()==raw for p,raw in before.items())
