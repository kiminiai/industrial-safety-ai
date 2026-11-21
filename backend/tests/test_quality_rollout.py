import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.team_continuity import create_router
from scripts.team_continuity import router_arguments
from scripts.check_startup_paths import check
from test_startup_path_preflight import runtime

def test_new_backend_pair_keeps_api_headers_and_existing_tbm_target():
    seen=[]
    def upstream(request):
        seen.append(request)
        return httpx.Response(200,stream=httpx.ByteStream(b'{"ok":true}'))
    app=create_router(api_target='http://127.0.0.1:8060',port=8061,
        tbm_target='http://127.0.0.1:8057',frontend_from_api=True,transport=httpx.MockTransport(upstream))
    with TestClient(app,base_url='https://synthetic.ts.net') as c:
        assert c.get('/api/v1/capabilities',headers={'Authorization':'Bearer synthetic'}).status_code==200
        assert str(seen[-1].url)=='http://127.0.0.1:8060/api/v1/capabilities'
        assert seen[-1].headers['authorization']=='Bearer synthetic'
        c.get('/tbm/api/status')
        assert str(seen[-1].url)=='http://127.0.0.1:8057/tbm/api/status'

@pytest.mark.parametrize('target,frontend',[('http://127.0.0.1:8058',True),('http://127.0.0.1:8060',False)])
def test_new_pair_does_not_accept_unreviewed_combinations(target,frontend):
    with pytest.raises(ValueError):
        create_router(api_target=target,port=8061,tbm_target='http://127.0.0.1:8057',frontend_from_api=frontend)

def test_recovery_arguments_and_preflight_keep_frontend_unchanged(runtime):
    p=runtime/'team-continuity-1119/startup.json';cfg=json.loads(p.read_text())
    cfg.update(tbm_port=8057,router_port=8061,frontend_from_api=True)
    p.write_text(json.dumps(cfg))
    p=runtime/'release.json';gateway=json.loads(p.read_text());gateway['gateway_port']=8060;p.write_text(json.dumps(gateway))
    assert check(runtime)['ready']
    args=router_arguments(cfg)
    assert args[args.index('--api-target')+1]=='http://127.0.0.1:8060'
    assert args[args.index('--tbm-target')+1]=='http://127.0.0.1:8057'
    assert args[args.index('--port')+1]=='8061' and '--frontend-from-api' in args
