"""Explicit local MySQL administration. Secrets are read from environment only."""
import argparse
import json
import os
import sys
from pathlib import Path
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects.mysql import dialect
from sqlalchemy.exc import SQLAlchemyError
from .db import Database, database_url_from_env
from . import tables as t
from .migration import migrate_sqlite,backup_snapshot,restore_snapshot
from .operations import recover_stale_drafts


def mysql_schema_sql():
    d=dialect()
    pieces=['-- MySQL 8.4 / InnoDB / utf8mb4. Apply via python -m app.manage init.']
    for table in t.metadata.sorted_tables:
        pieces.append(str(CreateTable(table,if_not_exists=True).compile(dialect=d)).strip()+';')
        for index in sorted(table.indexes,key=lambda x:x.name):
            pieces.append(str(CreateIndex(index).compile(dialect=d)).strip()+';')
    return '\n'.join(line.rstrip() for line in '\n\n'.join(pieces).splitlines())+'\n'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('schema-sql'); sub.add_parser('init'); sub.add_parser('check')
    m=sub.add_parser('migrate-sqlite'); m.add_argument('--source',type=Path,required=True); m.add_argument('--dry-run',action='store_true')
    b=sub.add_parser('backup'); b.add_argument('--output',type=Path,required=True)
    r=sub.add_parser('restore'); r.add_argument('--source',type=Path,required=True)
    recovery=sub.add_parser('recover-stale-drafts')
    recovery.add_argument('--older-than-minutes',type=int,default=10)
    recovery.add_argument('--apply',action='store_true')
    recovery.add_argument('--confirm-workers-stopped',action='store_true')
    a=p.parse_args()
    if a.command=='schema-sql':
        print(mysql_schema_sql(),end=''); return
    try:
        db=Database(database_url_from_env())
        try:
            if a.command=='init': db.initialize(); report={'schema_version':t.SCHEMA_VERSION,'storage':'mysql'}
            elif a.command=='check': db.check_ready(deep=True); report={'ready':True,'storage':'mysql'}
            elif a.command=='recover-stale-drafts':
                db.check_ready()
                report=recover_stale_drafts(db,older_than_minutes=a.older_than_minutes,apply=a.apply,workers_stopped=a.confirm_workers_stopped)
            elif a.command=='migrate-sqlite': report=migrate_sqlite(a.source,db,dry_run=a.dry_run)
            elif a.command=='backup':
                db.check_ready(); backup=backup_snapshot(db)
                # Refuse overwrite; user chooses a new backup filename each time.
                fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(backup,f,ensure_ascii=False)
                report={'backup_written':True,'contains_enterprise_data':True,'tables':{k:len(v) for k,v in backup['tables'].items()}}
            else:
                if a.source.stat().st_size>256*1024*1024: raise ValueError('Backup exceeds bounded import size.')
                report=restore_snapshot(db,json.loads(a.source.read_text(encoding='utf-8')))
            print(json.dumps(report,ensure_ascii=False,indent=2))
        finally: db.close()
    except (SQLAlchemyError,ModuleNotFoundError) as exc:
        # Never print a URL, credentials, parameters or raw database error.
        p.exit(2,f'Database operation failed ({type(exc).__name__}); check private configuration and server access.\n')
    except (ValueError,RuntimeError,OSError) as exc:
        p.exit(2,f'Operation rejected: {exc}\n')

if __name__=='__main__': main()
