from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tbm_reference_mvp.integration import compose_service


def test_composed_tbm_starts_and_stops_its_tracing_lifecycle():
    states=[]
    @asynccontextmanager
    async def life(app):
        states.append('started')
        try:yield
        finally:states.append('stopped')
    main=FastAPI();tbm=FastAPI(lifespan=life)
    with TestClient(compose_service(main,tbm,react_tbm=True)):
        assert states==['started']
    assert states==['started','stopped']
