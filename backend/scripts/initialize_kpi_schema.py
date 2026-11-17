"""Explicit additive account-schema upgrade. Save an offline backup before DDL."""
import argparse
import json
import os
from pathlib import Path

from sqlalchemy import inspect, select

from app.access_store import AccessStore, metadata
from app.access_backup import digest, validate
from app.schema_validation import verify_table_shapes


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--backup',required=True,type=Path)
    args=parser.parse_args()
    if args.backup.exists():raise ValueError('Do not overwrite an existing private backup.')
    store=AccessStore(os.environ['AUTH_DATABASE_URL'])
    try:
        with store.engine.connect() as c:
            present=set(inspect(c).get_table_names())
            if present-set(metadata.tables):raise ValueError('Unexpected tables; verify the dedicated account database.')
            verify_table_shapes(c,metadata.tables,present,allow_partial=True)
            tables={t.name:[dict(r) for r in c.execute(select(t)).mappings()] for t in metadata.sorted_tables if t.name in present}
        data=dict(format='service-access-v2',source_database=store.engine.url.database,tables=tables)
        backup={**data,'sha256':digest(data)}
        validate(backup)
        with args.backup.open('x',encoding='utf-8') as f:json.dump(backup,f,ensure_ascii=False)
        store.initialize()
        print('Account schema verified and missing tables added. Existing rows preserved. Keep backup private.')
    finally:store.engine.dispose()


if __name__=='__main__':main()
