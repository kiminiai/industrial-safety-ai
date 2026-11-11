import asyncio
import sqlite3
from pathlib import Path
import pytest
from app.generation import DraftService
from app.models import DraftRequest
from app.errors import DomainError
from test_integrations import FakeLocalModel
from app.db import Database


def test_busy_request_does_not_start_second_run(client):
    repo=client.app.state.repository
    cid=repo.catalog()['items'][0]['chunk_id']
    request=DraftRequest(work_text='가상 작업',chunk_ids=[cid])
    started=asyncio.Event()
    class WaitingModel(FakeLocalModel):
        async def generate(self, **kwargs):
            started.set()
            await asyncio.Event().wait()
    provider=WaitingModel()
    service=DraftService(repo,provider,timeout_seconds=2)
    async def run():
        first=asyncio.create_task(service.generate(request))
        await asyncio.wait_for(started.wait(), 5)
        with pytest.raises(DomainError) as exc:
            await service.generate(request)
        assert exc.value.code=='MODEL_BUSY'
        first.cancel()
        with pytest.raises(asyncio.CancelledError): await first
    asyncio.run(run())
    with repo.db.session() as db:
        runs=db.execute('SELECT status,error_code FROM ai_runs').fetchall()
        assert len(runs)==1 and (runs[0]['status'],runs[0]['error_code'])==('failed','CANCELLED')


def test_backup_restore(client,tmp_path):
    from app.migration import backup_snapshot, restore_snapshot
    source=client.app.state.repository.db
    backup=backup_snapshot(source)
    db=Database.for_test(tmp_path/'restored.sqlite3'); db.initialize()
    result=restore_snapshot(db,backup)
    assert result['mode']=='copied_and_verified'
    with db.session() as c:
        assert c.execute('SELECT count(*) FROM source_records').fetchone()[0]==2
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not list(c.execute('PRAGMA foreign_key_check'))
