import hashlib
import json
from pathlib import Path
import httpx
import pytest
from app import tbm_schema, field_observations
from app.migration import canonical, digest, backup_snapshot
from scripts import team_ops as ops


def private_config(tmp_path):
    path=tmp_path/'private'/'store.json'
    path.parent.mkdir(exist_ok=True)
    return path


@pytest.mark.parametrize('extensions',['none','tbm','observations','both'])
def test_backup_readback_preserves_tables_and_does_not_change_source(client,tmp_path,extensions):
    db=client.app.state.repository.db
    if extensions in ('tbm','both'):tbm_schema.initialize(db)
    if extensions in ('observations','both'):field_observations.initialize(db)
    before=backup_snapshot(db)
    first=ops.write_backup(db,private_config(tmp_path))
    second=ops.write_backup(db,private_config(tmp_path))
    assert first['backup_file']!=second['backup_file']
    assert first['verified'] and not first['restore_tested'] and not first['uploaded']
    written=json.loads(Path(first['backup_file']).read_text(encoding='utf-8'))
    assert written==before and backup_snapshot(db)==before
    checked=ops.verify_backup(Path(first['backup_file']))
    assert not checked['database_accessed'] and not checked['restore_tested']
    assert checked['table_counts']['source_records']==2


def rewrite(path,backup,manifest):
    payload=canonical(backup).encode()
    path.write_bytes(payload)
    manifest.update(bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest())
    path.with_suffix('.manifest.json').write_text(json.dumps(manifest),encoding='utf-8')


@pytest.mark.parametrize('change',['file','table_hash','schema','provenance','missing_table','extra_table','manifest_count','manifest_filename'])
def test_offline_check_rejects_corruption_and_does_not_repair_it(client,tmp_path,change):
    result=ops.write_backup(client.app.state.repository.db,private_config(tmp_path))
    path=Path(result['backup_file'])
    if change=='file':path.write_bytes(path.read_bytes()+b' ')
    else:
        backup=json.loads(path.read_text(encoding='utf-8'))
        manifest=json.loads(path.with_suffix('.manifest.json').read_text(encoding='utf-8'))
        if change=='table_hash':backup['tables']['source_records'][0]['management_id']='changed'
        if change=='schema':
            backup['tables']['source_records'][0]['source_row']=True
            backup['hashes']['source_records']=digest(backup['tables']['source_records'])
        if change=='provenance':
            backup['tables']['source_records'][0]['raw_json']='{}'
            backup['hashes']['source_records']=digest(backup['tables']['source_records'])
        if change=='missing_table':
            backup['tables'].pop('sites');backup['hashes'].pop('sites')
        if change=='extra_table':
            backup['tables']['unknown']=[];backup['hashes']['unknown']=digest([])
        if change=='manifest_count':manifest['table_counts']['source_records']=999
        if change=='manifest_filename':manifest['file']='another.json'
        rewrite(path,backup,manifest)
    unchanged=path.read_bytes()
    with pytest.raises(ValueError):ops.verify_backup(path)
    assert path.read_bytes()==unchanged


def test_backup_refuses_a_git_checkout_before_reading_the_db(tmp_path):
    repo=tmp_path/'repo';repo.mkdir();(repo/'.git').mkdir()
    class NoDB:
        def check_ready(self,**kw):pytest.fail('Must reject the destination first')
    with pytest.raises(ValueError):ops.write_backup(NoDB(),repo/'private'/'store.json')
    assert not (repo/'private/backups').exists()


def test_verification_cli_does_not_connect_to_a_database_or_print_rows(client,tmp_path,monkeypatch,capsys):
    result=ops.write_backup(client.app.state.repository.db,private_config(tmp_path))
    monkeypatch.setattr(ops,'Database',lambda *a,**kw:pytest.fail('Offline verification accessed DB'))
    assert ops.main(['verify-backup','--backup',result['backup_file']])==0
    output=capsys.readouterr().out
    assert '가상' not in output and json.loads(output)['database_accessed'] is False


def test_repeated_backup_never_overwrites_an_existing_file(client,tmp_path,monkeypatch):
    class FixedID:hex='a'*32
    monkeypatch.setattr(ops,'uuid4',lambda:FixedID())
    class Clock:
        @staticmethod
        def now(zone):return __import__('datetime').datetime(2026,11,12,tzinfo=zone)
    monkeypatch.setattr(ops,'datetime',Clock)
    cfg=private_config(tmp_path)
    first=ops.write_backup(client.app.state.repository.db,cfg)
    path=Path(first['backup_file']);original=path.read_bytes()
    with pytest.raises(FileExistsError):ops.write_backup(client.app.state.repository.db,cfg)
    assert path.read_bytes()==original and ops.verify_backup(path)['verified']


@pytest.mark.parametrize('mismatch',[False,True])
@pytest.mark.parametrize('incoming',['ok','blocked'])
@pytest.mark.parametrize('release_fault',['none','old_api','unavailable'])
def test_check_compares_the_configured_corpus_without_writes_or_exposing_logins(tmp_path,monkeypatch,mismatch,incoming,release_fault):
    from scripts.store import initialize_config
    config=private_config(tmp_path)
    initialize_config(config)
    values=json.loads(config.read_text(encoding='utf-8'))
    values.update(data_mode='prepared',corpus_path='corpus.jsonl',source_sha256='b'*64,
                  api_port=8000,llm_port=8001,llm_backend='openai',llm_model='synthetic-model')
    config.write_text(json.dumps(values),encoding='utf-8')
    corpus=config.parent/'corpus.jsonl';corpus.write_text('synthetic-corpus')
    dist=tmp_path/'dist';dist.mkdir();(dist/'index.html').write_text('synthetic')
    team=config.parent/'team-server.json'
    team.write_text(json.dumps(dict(public_origin='https://device.test-tailnet.ts.net',api_origin='http://127.0.0.1:8000',
        allowed_logins=['private-login@example.test'],frontend_dist=str(dist))),encoding='utf-8')
    monkeypatch.setattr(ops,'inspect_team_stack',lambda *a:{'checks':{'existing_read_path':'ok'}})
    monkeypatch.setattr(ops,'check_dependencies',lambda cfg:None)
    monkeypatch.setattr(ops,'inspect_host',lambda *a:{'tailnet_incoming':incoming})
    calls=[]
    def respond(request):
        calls.append(request)
        if request.url.path=='/service-release':
            assert 'X-Project-Key' not in request.headers
            if release_fault=='unavailable':return httpx.Response(503,json={'ready':False})
            return httpx.Response(200,json={'ready':True,'frontend_matches_startup':True,
                'running_backend_commit':('b' if release_fault=='old_api' else 'a')*40})
        return httpx.Response(200,json={'backend_commit':'a'*40,'search':{'source_sha256':'b'*64,
            'corpus_sha256':'0'*64 if mismatch else hashlib.sha256(corpus.read_bytes()).hexdigest()}})
    report=ops.inspect_team(config,team,transport=httpx.MockTransport(respond))
    assert report['ready'] is (not mismatch and incoming=='ok' and release_fault=='none')
    assert report['allowed_account_count']==1
    assert report['database_writes_requested'] is False and not report['model_inference_tested']
    assert 'private-login' not in json.dumps(report)
    assert len(calls)==2 and all(call.method=='GET' for call in calls) and calls[0].url.host=='127.0.0.1'


def test_cli_redacts_private_failure_details(monkeypatch,capsys):
    monkeypatch.setattr(ops,'inspect_team',lambda *a:(_ for _ in ()).throw(ValueError('private-key-value')))
    assert ops.main(['check','--config','missing','--team-config','missing'])==2
    assert 'private-key-value' not in capsys.readouterr().out
