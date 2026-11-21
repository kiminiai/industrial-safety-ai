import httpx
import pytest
from fastapi.testclient import TestClient
from app.team_continuity import create_router
from scripts.team_continuity import router_arguments


@pytest.mark.parametrize('router,gateway',[(8055,8056),(8059,8058),(8061,8060),(8065,8064),(8067,8066),(8069,8068),(8071,8070),(8081,8080),(8083,8082),(8073,8070)])
def test_supervisor_recovers_the_actual_gateway_of_each_release(router,gateway):
    from scripts.team_continuity import gateway_port_for_router
    assert gateway_port_for_router(router)==gateway


@pytest.mark.parametrize('router_port,gateway_port',[(8055,8056),(8059,8058),(8061,8060),(8065,8064),(8067,8066),(8069,8068),(8071,8070),(8081,8080),(8083,8082),(8073,8070)])
def test_reviewed_release_routes_old_tokens_and_new_api_without_rewriting_headers(router_port,gateway_port):
    seen=[]
    def upstream(request):
        seen.append(request)
        if request.url.path=='/tbm/api/status':
            return httpx.Response(200,json={'database':'mysql','token':'worker-'+str(request.url.port)})
        return httpx.Response(200,stream=httpx.ByteStream(str(request.url.port).encode()))
    with TestClient(create_router(port=router_port,api_target='http://127.0.0.1:'+str(gateway_port),
                    tbm_target='http://127.0.0.1:'+str(8072 if router_port in (8073,8081,8083) else 8057),frontend_from_api=True,
                    transport=httpx.MockTransport(upstream))) as client:
        for port in (8040,8041,8047,8048,8049,8057):
            reply=client.post('/tbm/api/preview',content=b'unchanged',
                              headers={'X-TBM-Token':'worker-'+str(port),'Authorization':'Bearer unchanged'})
            assert reply.text==str(port)
            assert seen[-1].content==b'unchanged'
            assert seen[-1].headers['authorization']=='Bearer unchanged'
        for path in ('/','/service-release','/api/v1/capabilities','/assets/app.js'):
            assert client.get(path).text==str(gateway_port)
    args=router_arguments({'tbm_port':8072 if router_port in (8073,8081,8083) else 8057,'router_port':router_port,'frontend_from_api':True})
    assert args[-1]=='--frontend-from-api'
    assert 'http://127.0.0.1:'+str(gateway_port) in args


@pytest.mark.parametrize('change',[{'port':8051},{'api_target':'http://127.0.0.1:8043'},
                                  {'tbm_target':'http://127.0.0.1:8048'},{'frontend_from_api':False},
                                  {'api_target':'http://127.0.0.1:8058'},{'port':8059}])
def test_release_rejects_mixed_slots(change):
    options=dict(port=8055,api_target='http://127.0.0.1:8056',tbm_target='http://127.0.0.1:8057',frontend_from_api=True)
    options.update(change)
    with pytest.raises(ValueError):create_router(**options)


def test_reference_paths_survive_startup_without_enabling_unreviewed_records(tmp_path):
    from scripts.start_team_store import reviewed_reference_env
    assert reviewed_reference_env({})=={}
    config={}
    for key in ('reviewed_kosha_candidates','reviewed_kosha_source_csv','reviewed_kosha_reviews'):
        source=tmp_path/key;source.write_text('local-only',encoding='utf-8');config[key]=str(source)
    assert set(reviewed_reference_env(config))=={'SAFEMATE_KOSHA_CANDIDATES','SAFEMATE_KOSHA_SOURCE_CSV','SAFEMATE_KOSHA_REVIEWS'}
    config.pop('reviewed_kosha_reviews')
    with pytest.raises(ValueError):reviewed_reference_env(config)
