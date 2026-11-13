import httpx
import pytest
from fastapi.testclient import TestClient
from app import team_gateway as gateway
from test_team_gateway import settings,headers,KEY


@pytest.mark.parametrize('fault',['none','asset_changed','index_removed','api_down','api_html','missing_commit'])
def test_release_reports_actual_build_and_running_api_without_private_data(tmp_path,monkeypatch,fault):
    cfg=settings(tmp_path);calls=[]
    monkeypatch.setattr(gateway,'running_commit',lambda:'b'*40)
    def upstream(request):
        calls.append(request)
        assert request.method=='GET' and request.url.path=='/api/v1/capabilities'
        assert request.headers['X-Project-Key']==KEY
        if fault=='api_down':raise httpx.ConnectError('private-error')
        if fault=='api_html':return httpx.Response(200,text='<html>private-detail</html>')
        return httpx.Response(200,json={'backend_commit':None if fault=='missing_commit' else 'a'*40,
                                      'ignored_private_field':'must-not-leak'})
    app=gateway.make_gateway(cfg,transport=httpx.MockTransport(upstream))
    before=gateway.frontend_build_id(cfg.dist)
    if fault=='asset_changed':(cfg.dist/'assets/app.js').write_text('changed-bundle')
    if fault=='index_removed':(cfg.dist/'index.html').unlink()
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        denied=client.get('/service-release')
        assert denied.status_code==403 and calls==[]
        response=client.get('/service-release',headers=headers())
        data=response.json()
        assert data['ready'] is (fault=='none')
        assert response.status_code==(200 if fault=='none' else 503)
        assert data['frontend_build_id']==before==response.headers['x-ui-build']
        assert data['gateway_commit']=='b'*40
        assert data['frontend_matches_startup'] is (fault not in ('asset_changed','index_removed'))
        assert not data['frontend_source_commit_inferred'] and not data['browser_cache_checked']
        assert not data['database_writes_requested'] and not data['model_inference_tested']
        assert response.headers['cache-control']=='no-store'
        assert 'private-' not in response.text and 'must-not-leak' not in response.text and KEY not in response.text
        assert len(calls)==1


def test_html_and_assets_have_the_same_build_identity_and_no_store(tmp_path):
    app=gateway.make_gateway(settings(tmp_path))
    with TestClient(app,client=('127.0.0.1',1234)) as client:
        html=client.get('/assessment/new',headers=headers())
        asset=client.get('/assets/app.js',headers=headers())
        assert html.headers['x-ui-build']==asset.headers['x-ui-build']
        assert len(html.headers['x-ui-build'])==64
        assert html.headers['cache-control']==asset.headers['cache-control']=='no-store'


def test_build_identity_depends_on_asset_bytes_not_only_index(tmp_path):
    cfg=settings(tmp_path);first=gateway.frontend_build_id(cfg.dist)
    (cfg.dist/'assets/app.js').write_text('different-assets-same-html')
    assert gateway.frontend_build_id(cfg.dist)!=first


def test_oversized_build_is_rejected(tmp_path,monkeypatch):
    cfg=settings(tmp_path);monkeypatch.setattr(gateway,'MAX_RESPONSE',4)
    with pytest.raises(ValueError):gateway.frontend_build_id(cfg.dist)
