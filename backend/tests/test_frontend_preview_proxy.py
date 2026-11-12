import io,json
import pytest
from scripts.frontend_preview_proxy import origin,relay

TEAM='https://synthetic.tail-example.ts.net'
class Reply(io.BytesIO):
 status=200
 headers={'Content-Type':'application/json','X-Team-Request-ID':'trace','Set-Cookie':'private'}
def test_preview_relay_has_no_key_and_preserves_exact_search_context():
 seen=[]
 def opened(req,timeout):seen.append(req);return Reply(b'{"items":[]}')
 status,headers,body=relay(TEAM,'POST','/api/v1/search/risk-candidates',{'Content-Type':'application/json','X-Project-Key':'private-key','Cookie':'private-cookie','Tailscale-User-Login':'spoof'},b'{"query":"synthetic"}',opener=opened)
 assert status==200 and json.loads(body)=={'items':[]}
 assert seen[0].get_header('Origin')==TEAM
 assert seen[0].data==b'{"query":"synthetic"}'
 assert seen[0].get_header('X-project-key') is None and seen[0].get_header('Cookie') is None
 assert seen[0].get_header('Tailscale-user-login') is None
 assert 'Set-Cookie' not in headers

@pytest.mark.parametrize('method,path',[('POST','/api/v1/drafts'),('POST','/api/v1/sites'),('POST','/api/v1/assessments'),('PUT','/api/v1/assessments/id'),('POST','/api/v1/tbm/assistant'),('DELETE','/api/v1/assessments/id')])
def test_dev_relay_forwards_writes_and_idempotency(method,path):
 seen=[]
 def opened(req,timeout):seen.append(req);return Reply(b'{"ok":true}')
 status,_,_=relay(TEAM,method,path,{'Content-Type':'application/json','Idempotency-Key':'test-request-001'},b'{"title":"synthetic"}',opener=opened)
 assert status==200 and seen[0].method==method
 assert seen[0].data==b'{"title":"synthetic"}'
 assert seen[0].get_header('Idempotency-key')=='test-request-001'

@pytest.mark.parametrize('target',['//external.example/api/v1/sites','https://external.example/api/v1/sites','/api/v1/sites\r\nX: bad'])
def test_alternate_destinations_rejected(target):assert relay(TEAM,'GET',target,{},b'')[0]==400

@pytest.mark.parametrize('value',['http://device.ts.net','https://example.com','https://user:key@device.ts.net','https://device.ts.net/?key=secret'])
def test_only_reviewed_team_https_origin(value):
 with pytest.raises(ValueError):origin(value)

def test_transport_error_does_not_leak_private_details():
 from urllib.error import URLError
 def failed(*a,**k):raise URLError('private-host-secret')
 status,_,body=relay(TEAM,'GET','/ready',{},b'',opener=failed)
 assert status==502 and b'private-host-secret' not in body


def test_typed_conflict_is_not_misreported_as_auth_failure():
 from urllib.error import HTTPError
 def failed(*a,**k):raise HTTPError(TEAM,409,'conflict',{'Content-Type':'application/json','X-Team-Request-ID':'trace'},io.BytesIO(b'{"error":{"code":"VERSION_CONFLICT","message":"Reload latest version"}}'))
 status,headers,body=relay(TEAM,'PUT','/api/v1/assessments/id',{},b'{}',opener=failed)
 assert status==409 and json.loads(body)['error']['code']=='VERSION_CONFLICT'
 assert headers['X-Team-Request-ID']=='trace'

def test_non_api_route_cannot_be_used_as_general_proxy():
 assert relay(TEAM,'POST','/admin',{},b'{}')[0]==403
