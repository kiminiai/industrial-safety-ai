"""TBM-only composition: leave the existing gateway/API/frontend files untouched."""
from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.responses import RedirectResponse


class ServiceBridge:
    """Connect only the TBM menu; never intercept assessment APIs or draft data."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'GET':
            return await self.app(scope, receive, send)
        start = None
        parts = []
        inject = False

        async def intercept(message):
            nonlocal start, inject
            if message['type'] == 'http.response.start':
                headers = dict(message['headers'])
                inject = (message['status'] == 200
                          and b'text/html' in headers.get(b'content-type', b'')
                          and b'content-encoding' not in headers)
                if inject:
                    start = message
                else:
                    await send(message)
            elif message['type'] == 'http.response.body' and inject:
                parts.append(message.get('body', b''))
                if not message.get('more_body', False):
                    body = b''.join(parts)
                    helper = b'<script src="/tbm/assets/main-navigation.js" defer></script>'
                    if b'</head>' in body:
                        body = body.replace(b'</head>', helper + b'</head>', 1)
                    else:
                        body += helper
                    headers = [(k, v) for k, v in start['headers']
                               if k.lower() not in (b'content-length', b'etag')]
                    headers.append((b'content-length', str(len(body)).encode()))
                    await send({**start, 'headers': headers})
                    await send({'type': 'http.response.body', 'body': body})
            else:
                await send(message)
        await self.app(scope, receive, intercept)


def compose_service(main_app, tbm_app, *, react_tbm=False):
    @asynccontextmanager
    async def lifespan(app):
        async with main_app.router.lifespan_context(main_app):
            async with tbm_app.router.lifespan_context(tbm_app):
                yield

    async def tbm_redirect(request):
        return RedirectResponse('/tbm/' + ('?' + request.url.query if request.url.query else ''), 307)

    if react_tbm:
        # React owns the document and SPA navigation. Only /tbm/api and old static
        # resources fall through to the TBM backend; no injected redirect script.
        return Starlette(routes=[Route('/tbm', main_app), Route('/tbm/', main_app),
                                  Mount('/tbm', app=tbm_app),
                                  Mount('/', app=main_app)], lifespan=lifespan)
    # Exact route precedes the mount, preserving every other existing route.
    return Starlette(routes=[Route('/tbm', tbm_redirect),
                              Mount('/tbm', app=tbm_app),
                              Mount('/', app=ServiceBridge(main_app))], lifespan=lifespan)


def factory():
    import json
    import os
    from pathlib import Path
    from urllib.parse import urlsplit
    from app.team_gateway import create_app as existing_gateway
    from .run_local import configure_database
    from .service import create_app
    config = json.loads(Path(os.environ['TEAM_SERVER_CONFIG']).read_text(encoding='utf-8'))
    host = urlsplit(config['public_origin']).netloc
    configure_database()
    tbm = create_app(team_host=host, team_users={v.casefold() for v in config['allowed_logins']})
    index = Path(config['frontend_dist'])/'index.html'
    react_tbm = 'name="safemate-tbm-ui" content="react-integrated"' in index.read_text(encoding='utf-8')
    return compose_service(existing_gateway(), tbm, react_tbm=react_tbm)
