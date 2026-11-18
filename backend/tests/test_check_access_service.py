import json
import httpx
import pytest
from app.access_store import AccessStore
from scripts.check_access_service import inspect_access


@pytest.mark.parametrize('role',['admin','worker','developer'])
@pytest.mark.parametrize('enforced',[False,True])
@pytest.mark.parametrize('failure',[None,'mode','identity','summary','contract','network'])
def test_read_only_checks_detect_failures_and_never_return_private_details(tmp_path,role,enforced,failure):
    store=AccessStore('sqlite:///'+str(tmp_path/'access.sqlite'),test=True);store.initialize()
    user=store.create_user('private@example.test','synthetic-private-password','비공개 표시명',role)
    private=tmp_path/'private.json';private.write_text(json.dumps({'auth_database_url':'unused','api_key':'private-project-secret'}))
    team=tmp_path/'team.json';team.write_text(json.dumps({'public_origin':'https://test.example.ts.net','api_origin':'http://127.0.0.1:8000','allowed_logins':['private@example.test']}))
    def respond(request):
        assert request.method=='GET'
        assert request.url.host in ('127.0.0.1','test.example.ts.net')
        if request.url.host!='127.0.0.1':assert 'X-Project-Key' not in request.headers
        if failure=='network':raise httpx.ConnectError('private-server-error')
        path=request.url.path
        if path.endswith('/capabilities'):
            return httpx.Response(200,json={'user_access':{'configured':True,'identity_mode':'password' if failure=='mode' else 'tailscale_or_password' if enforced else 'tailscale','workflow_enforced':enforced}})
        if path.endswith('/auth/me'):return httpx.Response(200,json={**user,'username':'forged' if failure=='identity' else user['username']})
        if path.endswith('/notifications'):return httpx.Response(200,json={'items':[],'unread_count':0})
        if path.endswith('/summary'):
            if failure=='summary':return httpx.Response(500,json={'private':'secret'})
            return httpx.Response(200 if role=='developer' else 403,json={'items':[],'measurement':'client_reported','automatic_dropout_inference':False})
        if path=='/openapi.json':return httpx.Response(200,json={'paths':{} if failure=='contract' else {'/api/v1/telemetry/visits':{'put':{}}}})
        raise AssertionError(path)
    result=inspect_access(private,team,transport=httpx.MockTransport(respond),store_factory=lambda _:store)
    assert result['ready'] is (failure is None)
    assert result['database_writes_requested'] is False and result['team_member_devices_tested'] is False
    output=json.dumps(result)
    assert all(secret not in output for secret in ['private@example.test','private-project-secret','비공개','private-server-error'])
