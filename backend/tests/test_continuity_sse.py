import asyncio
import httpx
import pytest

from app.team_continuity import create_router
from fastapi.testclient import TestClient


@pytest.mark.parametrize('status', [401, 403, 503])
def test_notification_stream_preserves_upstream_error(status):
    def upstream(request):
        return httpx.Response(status, json={'error': {'code': 'UPSTREAM_ERROR'}})
    with TestClient(create_router(transport=httpx.MockTransport(upstream))) as client:
        response = client.get('/api/v1/notifications/events')
        assert response.status_code == status
        assert response.json() == {'error': {'code': 'UPSTREAM_ERROR'}}


def test_notification_stream_preserves_transport_failure():
    def upstream(request):
        raise httpx.ConnectError('offline', request=request)
    with TestClient(create_router(transport=httpx.MockTransport(upstream))) as client:
        response = client.get('/api/v1/notifications/events')
        assert response.status_code == 503
        assert response.json()['error']['code'] == 'TEAM_UPSTREAM_UNAVAILABLE'


def test_notification_stream_delivers_before_completion_and_closes_on_disconnect():
    async def exercise():
        first = asyncio.Event()
        closed = asyncio.Event()
        disconnect = asyncio.Event()
        release = asyncio.Event()
        messages = []

        class Events(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'event: heartbeat\ndata: {}\n\n'
                await release.wait()

            async def aclose(self):
                closed.set()

        def upstream(request):
            assert request.headers['authorization'] == 'Bearer test'
            assert request.headers['last-event-id'] == 'previous'
            return httpx.Response(200, headers={'Content-Type': 'text/event-stream',
                                              'Cache-Control': 'no-store'}, stream=Events())

        app = create_router(transport=httpx.MockTransport(upstream))
        body_received = False

        async def receive():
            nonlocal body_received
            if not body_received:
                body_received = True
                return {'type': 'http.request', 'body': b'', 'more_body': False}
            await disconnect.wait()
            return {'type': 'http.disconnect'}

        async def send(message):
            messages.append(message)
            if message['type'] == 'http.response.body' and message.get('body'):
                first.set()

        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
                 'http_version': '1.1', 'method': 'GET', 'scheme': 'http',
                 'path': '/api/v1/notifications/events', 'raw_path': b'/api/v1/notifications/events',
                 'query_string': b'', 'root_path': '', 'server': ('test', 80),
                 'client': ('127.0.0.1', 1234),
                 'headers': [(b'host', b'test'), (b'authorization', b'Bearer test'),
                             (b'last-event-id', b'previous')]}
        async with app.router.lifespan_context(app):
            task = asyncio.create_task(app(scope, receive, send))
            try:
                await asyncio.wait_for(first.wait(), 1)
                assert not release.is_set()
                headers = dict(messages[0]['headers'])
                assert b'content-length' not in headers
                assert headers[b'cache-control'] == b'no-store'
                assert headers[b'x-accel-buffering'] == b'no'
                disconnect.set()
                await asyncio.wait_for(task, 2)
                assert closed.is_set()
            finally:
                release.set()
                disconnect.set()
                if not task.done():
                    await task
    asyncio.run(exercise())
