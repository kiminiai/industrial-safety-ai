"""No leaks on failed startup; supplied dependencies keep their ownership."""
import pytest
from fastapi.testclient import TestClient
from app.db import Database
from app.main import create_app
from conftest import KEY


def test_owned_database_closed_when_initialization_fails(tmp_path,monkeypatch):
    import app.main as main
    db=Database.for_test(tmp_path/'owned.db')
    calls=[]
    monkeypatch.setattr(main,'Database',lambda _:db)
    monkeypatch.setattr(db,'initialize',lambda: (_ for _ in ()).throw(RuntimeError('synthetic failure')))
    monkeypatch.setattr(db,'close',lambda: calls.append('closed'))
    app=create_app(database_url='synthetic-url',api_key=KEY)
    with pytest.raises(RuntimeError,match='synthetic failure'):
        with TestClient(app): pass
    assert calls==['closed']


def test_owned_database_closed_when_search_fails(tmp_path,monkeypatch):
    import app.main as main
    db=Database.for_test(tmp_path/'owned.db'); calls=[]
    monkeypatch.setattr(main,'Database',lambda _:db)
    monkeypatch.setattr(main,'search_from_env',lambda _:(_ for _ in ()).throw(RuntimeError('search failed')))
    original=db.close
    monkeypatch.setattr(db,'close',lambda:(calls.append('closed'),original()))
    with pytest.raises(RuntimeError,match='search failed'):
        with TestClient(create_app(database_url='synthetic-url',api_key=KEY)): pass
    assert calls==['closed']


def test_supplied_database_not_closed_by_app(tmp_path,monkeypatch):
    db=Database.for_test(tmp_path/'external.db');calls=[];original=db.close
    monkeypatch.setattr(db,'close',lambda:calls.append('closed'))
    try:
        with TestClient(create_app(database=db,api_key=KEY)) as c:
            assert c.get('/ready').status_code==200
        assert calls==[]
    finally:original()


def test_falsey_search_provider_is_not_discarded(tmp_path):
    class FalseySearch:
        def __bool__(self): return False
        def search(self,*args): return []
    db=Database.for_test(tmp_path/'falsey.db')
    try:
        with TestClient(create_app(database=db,api_key=KEY,search_provider=FalseySearch()),headers={'X-Project-Key':KEY}) as c:
            assert c.get('/api/v1/search?q=가상').status_code==200
    finally:db.close()
