"""Read-only team server diagnostics and private, non-overwriting logical backups."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import httpx
from sqlalchemy.exc import SQLAlchemyError
from app import tables as core
from app.db import Database
from app.migration import (backup_snapshot, canonical, ordered_tables,
                           validate_backup, validate_rows, verify_snapshot_integrity)
from app.team_gateway import GatewaySettings
from scripts.check_integration import inspect_team_stack
from scripts.store import Settings, check_dependencies
from scripts.check_tailnet_host import inspect_host

MAX_BACKUP_BYTES = 256 * 1024 * 1024
MANIFEST_FORMAT = 'safemate-private-backup-v1'


def inspect_backup(backup):
    tables = validate_backup(backup)
    allowed = set(core.LEGACY_TABLE_NAMES) | {'draft_requests'}
    if '-tbm-v1' in backup['format']:
        from app.tbm_schema import preparations, revisions, requests
        allowed |= {table.name for table in (preparations,revisions,requests)}
    if backup['format'].endswith('-observations-v1'):
        allowed.add('field_observations')
    permitted = [allowed]
    if backup['format'] == 'risk-backend-logical-v2':
        permitted.append(set(core.LEGACY_TABLE_NAMES))  # Older reviewed backups.
    if set(tables) not in permitted:
        raise ValueError('Backup tables do not match its format.')
    for table in ordered_tables(tables):
        validate_rows(table,tables[table.name])
    verify_snapshot_integrity(tables)
    return {name:len(rows) for name,rows in tables.items()}


def private_backup_folder(config_path):
    folder = config_path.resolve().parent/'backups'
    for ancestor in (folder,*folder.parents):
        if (ancestor/'.git').exists():
            raise ValueError('Keep private backup configuration outside Git checkouts.')
    folder.mkdir(parents=True,exist_ok=True)
    return folder


def write_backup(db,config_path):
    folder = private_backup_folder(config_path)
    db.check_ready(deep=True)
    snapshot = backup_snapshot(db)
    counts = inspect_backup(snapshot)
    payload = canonical(snapshot).encode('utf-8')
    if len(payload)>MAX_BACKUP_BYTES:
        raise ValueError('Backup exceeds the reviewed size limit.')
    stamp = datetime.now(timezone.utc)
    name = 'safemate-'+stamp.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:12]+'.json'
    path = folder/name
    manifest = {'format':MANIFEST_FORMAT,'file':name,'created_at':stamp.isoformat(),
                'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest(),
                'backup_format':snapshot['format'],'table_counts':counts}
    for target,data in ((path,payload),(path.with_suffix('.manifest.json'),canonical(manifest).encode('utf-8'))):
        fd = os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    # Read back what was actually written, not just the in-memory snapshot.
    result = verify_backup(path)
    return {'backup_file':str(path),'verified':result['verified'],'table_counts':counts,
            'contains_private_data':True,'uploaded':False,'restore_tested':False}


def load_verified_backup(path):
    """Return the exact bytes-derived snapshot whose manifest was checked."""
    path = Path(path)
    manifest_path = path.with_suffix('.manifest.json')
    if (path.is_symlink() or manifest_path.is_symlink() or not path.is_file()
            or not manifest_path.is_file() or path.stat().st_size>MAX_BACKUP_BYTES
            or manifest_path.stat().st_size>65536):
        raise ValueError('Backup or manifest is missing, oversized or a symlink.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    payload = path.read_bytes()
    if (not isinstance(manifest,dict) or manifest.get('format')!=MANIFEST_FORMAT
            or manifest.get('file')!=path.name or type(manifest.get('bytes')) is not int
            or manifest['bytes']!=len(payload) or manifest.get('sha256')!=hashlib.sha256(payload).hexdigest()):
        raise ValueError('Backup file integrity mismatch.')
    backup = json.loads(payload)
    counts = inspect_backup(backup)
    if counts!=manifest.get('table_counts') or backup['format']!=manifest.get('backup_format'):
        raise ValueError('Manifest does not describe the backup.')
    return backup, {'verified':True,'checks':['file_sha256','table_hashes','row_schema','source_provenance'],
            'table_counts':counts,'database_accessed':False,'restore_tested':False}


def verify_backup(path):
    return load_verified_backup(path)[1]


def inspect_team(config_path,team_path,*,transport=None):
    cfg = Settings(config_path)
    team = json.loads(team_path.read_text(encoding='utf-8'))
    validated = GatewaySettings(public_origin=team['public_origin'],api_origin=team['api_origin'],
        project_key=cfg.key,allowed_logins=team['allowed_logins'],dist=Path(team['frontend_dist']))
    if validated.api_origin!=cfg.url('api'):
        raise ValueError('Gateway and local configuration target different APIs.')
    with httpx.Client(base_url=cfg.url('api'),trust_env=False,follow_redirects=False,timeout=10,transport=transport) as api, \
         httpx.Client(base_url=validated.public_origin,trust_env=False,follow_redirects=False,timeout=10,transport=transport) as ui:
        result = inspect_team_stack(api,ui,cfg.key)
        api_commit=None
        try:
            caps = api.get('/api/v1/capabilities',headers={'X-Project-Key':cfg.key})
            caps.raise_for_status()
            api_commit=caps.json().get('backend_commit')
            search = caps.json().get('search',{})
            with cfg.corpus.open('rb') as source:
                checksum = hashlib.file_digest(source,'sha256').hexdigest()
            result['checks']['configured_corpus'] = ('ok' if search.get('source_sha256')==cfg.source
                and search.get('corpus_sha256')==checksum else 'mismatch')
        except (OSError,ValueError,TypeError,AttributeError,httpx.HTTPError):
            result['checks']['configured_corpus'] = 'unavailable'
        try:
            release=ui.get('/service-release')
            release.raise_for_status()
            data=release.json()
            result['checks']['served_release']=('ok' if data.get('ready') is True
                and data.get('frontend_matches_startup') is True and api_commit
                and data.get('running_backend_commit')==api_commit else 'mismatch')
        except (ValueError,TypeError,AttributeError,httpx.HTTPError):
            result['checks']['served_release']='unavailable'
    try:
        check_dependencies(cfg)
        result['checks']['local_db_and_model_list'] = 'ok'
    except (OSError,ValueError,KeyError,TypeError,httpx.HTTPError,SQLAlchemyError):
        result['checks']['local_db_and_model_list'] = 'unavailable'
    result['checks'].update(inspect_host(validated.public_origin,team.get('gateway_port',8040)))
    result.update(ready=all(v=='ok' for v in result['checks'].values()),
                  allowed_account_count=len(validated.allowed_logins),model_inference_tested=False,
                  browser_workflow_tested=False,database_writes_requested=False)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action',required=True)
    check = commands.add_parser('check')
    check.add_argument('--config',required=True,type=Path)
    check.add_argument('--team-config',required=True,type=Path)
    backup = commands.add_parser('backup')
    backup.add_argument('--config',required=True,type=Path)
    verify = commands.add_parser('verify-backup')
    verify.add_argument('--backup',required=True,type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action=='check':
            result = inspect_team(args.config,args.team_config)
        elif args.action=='verify-backup':
            result = verify_backup(args.backup)
        else:
            cfg = Settings(args.config)
            db = Database(cfg.db_url)
            try:result = write_backup(db,args.config)
            finally:db.close()
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if result.get('ready',result.get('verified',False)) else 2
    except (OSError,ValueError,KeyError,TypeError,AttributeError,httpx.HTTPError,SQLAlchemyError):
        # Never print credentials, DB URLs, raw rows or account logins.
        print(json.dumps({'status':'failed','action':args.action,'private_details_redacted':True}))
        return 2


if __name__=='__main__':sys.exit(main())
