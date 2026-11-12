"""Read-only SQLite v0.1 -> empty MySQL v0.2 migration, verified before commit.

No dropping tables, no disabling foreign keys, no rewriting the source SQLite.
Re-running with an identical target is a no-op; conflicting targets are rejected.
"""
import hashlib
import json
import sqlite3
import math
from pathlib import Path
from sqlalchemy import select, insert, func
from sqlalchemy.types import String, Integer, Float, Double
from . import tables as t
from .db import acquire_operation_lock


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(rows):
    h=hashlib.sha256()
    for row in rows:
        h.update(canonical(dict(row)).encode()); h.update(b'\n')
    return h.hexdigest()


def ordered_tables(names):
    from .tbm_schema import metadata as tbm_metadata
    from .field_observations import observations
    return [x for x in (*t.metadata.sorted_tables, *tbm_metadata.sorted_tables, observations) if x.name in names]


def _tbm_business_tables():
    from .tbm_schema import preparations, revisions, requests
    return {table.name: table for table in (preparations, revisions, requests)}


def _business_table_map():
    from .field_observations import observations
    return {**t.metadata.tables, **_tbm_business_tables(), observations.name:observations}



def read_legacy_sqlite(path):
    path=Path(path).resolve()
    if not path.is_file(): raise ValueError('Source SQLite file does not exist.')
    if path.stat().st_size > 256*1024*1024:
        raise ValueError('This bounded migration accepts SQLite files up to 256 MiB.')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    c.row_factory=sqlite3.Row
    try:
        c.execute('BEGIN')
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('Source integrity check failed.')
        if c.execute('PRAGMA foreign_key_check').fetchone(): raise ValueError('Source contains broken foreign keys.')
        versions=[r[0] for r in c.execute('SELECT version FROM schema_versions')]
        if versions!=[1]: raise ValueError('Expected the supplied v0.1 SQLite schema; use a reviewed migration for other versions.')
        names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        expected=set(t.LEGACY_TABLE_NAMES)|{'schema_versions'}
        if names != expected: raise ValueError('Unexpected/missing source tables; stop rather than silently dropping information.')
        result={}
        for table in ordered_tables(t.LEGACY_TABLE_NAMES):
            columns={r[1] for r in c.execute(f'PRAGMA table_info("{table.name}")')}
            if columns != set(table.c.keys()): raise ValueError(f'Source columns differ for {table.name}.')
            keys=','.join('"'+col.name+'"' for col in table.primary_key.columns)
            rows=[dict(r) for r in c.execute(f'SELECT * FROM "{table.name}" ORDER BY {keys}')]
            validate_rows(table,rows)
            result[table.name]=rows
        return result
    finally:
        c.rollback(); c.close()


def validate_rows(table,rows):
    if not isinstance(rows,list): raise ValueError('A table snapshot must be a list.')
    primary=set()
    for row in rows:
        if set(row)!=set(table.c.keys()): raise ValueError(f'Wrong columns in {table.name}.')
        pk=tuple(row[x.name] for x in table.primary_key.columns)
        if pk in primary: raise ValueError(f'Duplicate primary key in {table.name}.')
        primary.add(pk)
        for col in table.c:
            value=row[col.name]
            if value is None:
                if not col.nullable: raise ValueError(f'Unexpected null in {table.name}.{col.name}.')
                continue
            if isinstance(col.type,Integer):
                if isinstance(value,bool) or not isinstance(value,int) or not -2147483648<=value<=2147483647:
                    raise ValueError(f'Invalid integer in {table.name}.{col.name}.')
            elif isinstance(col.type,(Float,Double)):
                if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
                    raise ValueError(f'Invalid finite number in {table.name}.{col.name}.')
            elif isinstance(col.type,String):
                if not isinstance(value,str): raise ValueError('Expected string value in source.')
                try: value.encode('utf-8')
                except UnicodeEncodeError as exc:
                    raise ValueError(f'Invalid Unicode in {table.name}.{col.name}.') from exc
                if col.type.length and len(value)>col.type.length:
                    raise ValueError(f'{table.name}.{col.name} exceeds target length; no truncation allowed.')


def verify_snapshot_integrity(snapshot):
    """Application-level consistency that ordinary foreign keys cannot express."""
    docs={r['document_id']:r for r in snapshot['source_documents']}
    records={r['record_id']:r for r in snapshot['source_records']}
    counts={key:0 for key in docs}
    for row in records.values():
        if row['content_sha256'] != hashlib.sha256(row['raw_json'].encode()).hexdigest():
            raise ValueError('Source raw text hash mismatch; migration does not repair source data.')
        try:
            if not isinstance(json.loads(row['raw_json']),dict):raise ValueError
        except (ValueError,TypeError) as exc:
            raise ValueError('Source raw_json must contain a valid object.') from exc
        if row['document_id'] in counts:counts[row['document_id']]+=1
    all_docs_known=all(r['document_id'] in docs for r in records.values())
    for key,count in counts.items():
        if all_docs_known and count != docs[key]['record_count']:
            raise ValueError('Source document record_count mismatch.')
    for chunk in snapshot['document_chunks']:
        record=records.get(chunk['record_id'])
        if record and (record['document_id']!=chunk['document_id'] or record['source_row']!=chunk['source_row']):
            raise ValueError('Chunk provenance differs from its original record.')
    chunks={c['chunk_id']:c for c in snapshot['document_chunks']}
    for entry in snapshot['hazard_catalog']:
        chunk=chunks.get(entry['chunk_id'])
        if chunk and chunk['record_id']!=entry['record_id']:
            raise ValueError('Hazard catalog provenance mismatch.')


def table_rows(c,table):
    return [dict(r) for r in c.execute(select(table).order_by(*table.primary_key.columns))]


def apply_snapshot(target, snapshot, *, dry_run=False):
    """Caller supplies a trusted destination; runtime CLI accepts MySQL only."""
    names=set(snapshot)
    allowed=set(t.LEGACY_TABLE_NAMES)|{'draft_requests'}
    tbm_tables = _tbm_business_tables()
    from .field_observations import observations, installed as has_observations, verify as verify_observations, Observation
    core_names = names - {observations.name}
    include_tbm = core_names == allowed | set(tbm_tables)
    if core_names not in (set(t.LEGACY_TABLE_NAMES), allowed, allowed | set(tbm_tables)) or (
            observations.name in names and 'draft_requests' not in names):
        raise ValueError('Snapshot table set is not an approved schema.')
    from .tbm_schema import installed, check_ready as check_tbm_ready
    with target.engine.connect() as probe:
        has_tbm = installed(probe)
        if has_observations(probe):
            verify_observations(probe)
            allowed.add(observations.name)
        elif observations.name in names:
            raise ValueError('Initialize field observations before restoring this backup.')
    if include_tbm:
        check_tbm_ready(target, deep=True)
    if has_tbm:
        allowed |= set(tbm_tables)
    table_map = _business_table_map()
    for table in ordered_tables(names):
        validate_rows(table,snapshot[table.name])
        snapshot[table.name]=sorted(snapshot[table.name],key=lambda r:tuple(r[x.name] for x in table.primary_key.columns))
    verify_snapshot_integrity(snapshot)
    if observations.name in names:
        from uuid import UUID
        saved={(r['assessment_id'],r['version']) for r in snapshot['assessment_revisions']
               if json.loads(r['snapshot_json'])['document_state']=='saved'}
        for row in snapshot[observations.name]:
            value=Observation.model_validate_json(row['payload_json'])
            if ((row['assessment_id'],row['assessment_version']) not in saved or row['version']<1
                    or str(UUID(row['observation_id']))!=row['observation_id']
                    or (row['protocol'],row['scenario'])!=(value.protocol,value.scenario)):
                raise ValueError('Invalid observation or revision reference.')
    if include_tbm:
        from .tbm_backup import verify_tbm_snapshot
        verify_tbm_snapshot(snapshot)
    expected={name: {'rows':len(rows),'sha256':digest(rows)} for name,rows in snapshot.items()}
    target.check_ready()
    if dry_run:
        with target.session() as c:
            counts={name:c.execute(select(func.count()).select_from(table_map[name])).scalar() for name in allowed}
        return {'mode':'dry_run','target_dialect':target.dialect,'tables':expected,'target_counts':counts,'written':0}
    with target.session(write=True, exclusive=True) as c:
        acquire_operation_lock(c,'migration:all_business_tables_v2')
        existing={name:table_rows(c,table_map[name]) for name in allowed}
        populated=any(existing.values())
        if populated:
            if any(existing.get(name) for name in allowed-names):
                raise ValueError('Target has new runtime records; migration cannot overwrite them.')
            if all(digest(existing[name])==expected[name]['sha256'] for name in names):
                return {'mode':'already_identical','target_dialect':target.dialect,'tables':expected,'written':0}
            raise ValueError('Target is not empty and differs from the source. No overwrite is performed.')
        for table in ordered_tables(names):
            rows=snapshot[table.name]
            for start in range(0,len(rows),200):
                c.executemany(insert(table),rows[start:start+200])
        # Critical: verification occurs in the same transaction as the copy.
        for table in ordered_tables(names):
            actual=table_rows(c,table)
            if len(actual)!=expected[table.name]['rows'] or digest(actual)!=expected[table.name]['sha256']:
                raise ValueError(f'Post-copy verification failed for {table.name}; rollback required.')
    return {'mode':'copied_and_verified','target_dialect':target.dialect,'tables':expected,
            'written':sum(x['rows'] for x in expected.values())}


def migrate_sqlite(source,target,*,dry_run=False):
    return apply_snapshot(target,read_legacy_sqlite(source),dry_run=dry_run)


def backup_snapshot(db):
    names = set(t.LEGACY_TABLE_NAMES) | {'draft_requests'}
    from .tbm_schema import installed, verify_extension
    from .field_observations import observations, installed as has_observations, verify as verify_observations
    with db.session() as c:
        has_tbm = installed(c.connection)
        with_observations=has_observations(c.connection)
        if with_observations:
            verify_observations(c.connection)
            names.add(observations.name)
        if has_tbm:
            verify_extension(c.connection, allow_absent=False)
            names |= set(_tbm_business_tables())
        tables = {x.name: table_rows(c, x) for x in ordered_tables(names)}
    # Same transaction captures core sources/assessments and TBM references.
    return {'schema_version': t.SCHEMA_VERSION,
            'format': ('risk-backend-logical-v2-tbm-v1' if has_tbm else 'risk-backend-logical-v2')
                      + ('-observations-v1' if with_observations else ''),
            'tables': tables, 'hashes': {k: digest(v) for k, v in tables.items()}}


def validate_backup(backup):
    """Check the backup envelope without connecting to or changing a database."""
    if not isinstance(backup, dict):
        raise ValueError('Expected a backup object.')
    supported = {'risk-backend-logical-v2', 'risk-backend-logical-v2-tbm-v1'}
    supported |= {name+'-observations-v1' for name in supported}
    if backup.get('format') not in supported or backup.get('schema_version') != t.SCHEMA_VERSION:
        raise ValueError('Unrecognized backup format.')
    tables = backup.get('tables', {})
    if not isinstance(tables, dict) or not all(isinstance(rows,list) for rows in tables.values()):
        raise ValueError('Backup tables must contain row lists.')
    has_tbm = '-tbm-v1' in backup['format']
    if backup['format'].endswith('-observations-v1') != ('field_observations' in tables):
        raise ValueError('Backup format and observation table set do not match.')
    if has_tbm != set(_tbm_business_tables()).issubset(tables):
        raise ValueError('Backup format and TBM table set do not match.')
    if backup.get('hashes') != {k: digest(v) for k, v in tables.items()}:
        raise ValueError('Backup hash validation failed.')
    return tables


def restore_snapshot(db, backup):
    tables = validate_backup(backup)
    return apply_snapshot(db, tables)
