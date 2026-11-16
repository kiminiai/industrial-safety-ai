import httpx
from fastapi.testclient import TestClient
from app import team_gateway as gateway
from test_team_gateway import settings,headers,KEY


def test_authorized_sse_is_streamed_and_identity_role_cookies_are_not_forwarded(tmp_path):
    calls=[];closed=[]
    class Events(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'event: notification\n';yield b'data: {"test":true}\n\n'
        async def aclose(self):closed.append(True)
    def respond(request):
        calls.append(request)
        assert request.headers['authorization']=='Bearer synthetic-user-session'
        assert request.headers['X-Project-Key']==KEY
        assert 'X-User-Role' not in request.headers and 'Cookie' not in request.headers
        assert request.headers['last-event-id']=='41'
        return httpx.Response(200,headers={'Content-Type':'text/event-stream'},stream=Events())
    app=gateway.make_gateway(settings(tmp_path),transport=httpx.MockTransport(respond))
    with TestClient(app,client=('127.0.0.1',1)) as client:
        response=client.get('/api/v1/notifications/events?once=true',headers=headers(
            Authorization='Bearer synthetic-user-session',Cookie='ignored',**{'X-User-Role':'admin','Last-Event-ID':'41'}))
        assert response.status_code==200 and 'event: notification' in response.text
        assert response.headers['content-type'].startswith('text/event-stream')
    assert len(calls)==1 and closed


def test_sse_auth_failure_is_returned_once_without_reissuing_request(tmp_path):
    calls=[]
    def respond(request):calls.append(request);return httpx.Response(401,json={'error':{'code':'AUTH_REQUIRED'}})
    app=gateway.make_gateway(settings(tmp_path),transport=httpx.MockTransport(respond))
    with TestClient(app,client=('127.0.0.1',1)) as client:
        response=client.get('/api/v1/notifications/events',headers=headers())
        assert response.status_code==401 and response.json()['error']['code']=='AUTH_REQUIRED'
    assert len(calls)==1
