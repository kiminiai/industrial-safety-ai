"""Clone all selected service tables into NEW private databases; never switch production."""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import platform
import re
import secrets
import traceback

from sqlalchemy import MetaData, create_engine, inspect, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateTable, CreateIndex

from scripts.provision_login_database import root_url
from scripts.rehearse_business_restore import private_runtime, require_new_database


def encoded(value):
    if isinstance(value, bytes):return {'bytes_hex': value.hex()}
    if isinstance(value, (date, datetime, Decimal)):return {'type':type(value).__name__, 'value':str(value)}
    raise TypeError('Unsupported snapshot type')


def hashes(rows):
    return dict(Counter(hashlib.sha256(json.dumps(dict(row), sort_keys=True,
        ensure_ascii=False, default=encoded, allow_nan=False).encode()).hexdigest() for row in rows))


def pack(value):
    if value is None:return ['null',None]
    if isinstance(value,bytes):return ['bytes',value.hex()]
    if isinstance(value,datetime):return ['datetime',value.isoformat()]
    if isinstance(value,date):return ['date',value.isoformat()]
    if isinstance(value,Decimal):return ['decimal',str(value)]
    if type(value) in (str,int,float,bool,list,dict):return ['json',value]
    raise TypeError('Unsupported snapshot cell type')


def unpack(cell):
    kind,value = cell
    if kind == 'null' and value is None:return None
    if kind == 'bytes':return bytes.fromhex(value)
    if kind == 'datetime':return datetime.fromisoformat(value)
    if kind == 'date':return date.fromisoformat(value)
    if kind == 'decimal':return Decimal(value)
    if kind == 'json':return value
    raise ValueError('Unsupported backup cell')


def checked_name(name, protected):
    if not re.fullmatch(r'risk_restore_all_[0-9a-f]{16}_[1-9]', name) or name in protected:
        raise ValueError('Only a new isolated restore database is allowed')


def capture(engine):
    """One repeatable-read transaction; complete reflected table set, not app allowlist."""
    view = inspect(engine)
    if view.get_view_names():raise ValueError('Views require a separately reviewed restore')
    with engine.connect() as c:
        schema = engine.url.database
        for table, column in [('TRIGGERS','TRIGGER_SCHEMA'),('ROUTINES','ROUTINE_SCHEMA'),('EVENTS','EVENT_SCHEMA')]:
            count = c.execute(text(f'SELECT COUNT(*) FROM information_schema.{table} WHERE {column}=:schema'),
                              {'schema':schema}).scalar_one()
            if count:raise ValueError('Executable database objects require a separately reviewed restore')
    metadata = MetaData()
    metadata.reflect(engine)
    for table in metadata.tables.values():
        if view.get_table_options(table.name).get('mysql_engine', '').lower() != 'innodb':
            raise ValueError('Consistent snapshots require InnoDB tables')
        if table.schema is not None or any(fk.column.table.schema is not None for fk in table.foreign_keys):
            raise ValueError('Qualified cross-database references are not cloned')
    with engine.connect().execution_options(isolation_level='REPEATABLE READ') as c:
        with c.begin():
            # Consistent snapshot starts with the first InnoDB SELECT.
            rows = {table.name:[dict(row) for row in c.execute(select(table)).mappings()]
                    for table in metadata.sorted_tables}
    return metadata, rows


def restore_new(engine, metadata, rows, revoke_sessions, schema=None):
    if inspect(engine).get_table_names():raise ValueError('Target must have no tables')
    if schema is None:
        metadata.create_all(engine)
    else:
        with engine.begin() as c:
            for statement in schema:
                if not statement.lstrip().startswith(('CREATE TABLE ', 'CREATE INDEX ', 'CREATE UNIQUE INDEX ')):
                    raise ValueError('Backup contains an unsupported schema statement')
                c.exec_driver_sql(statement)
    expected = {name:[dict(row) for row in records] for name,records in rows.items()}
    if revoke_sessions:
        for row in expected.get('service_sessions', []):row['revoked'] = 1
    with engine.begin() as c:
        for table in metadata.sorted_tables:
            records = expected[table.name]
            for offset in range(0,len(records),200):
                c.execute(insert(table), records[offset:offset+200])
    copied = {}
    with engine.connect() as c:
        for table in metadata.sorted_tables:
            copied[table.name] = hashes(c.execute(select(table)).mappings())
    if copied != {name:hashes(records) for name,records in expected.items()}:
        raise ValueError('Restored table row counts or multiset hashes differ')
    return {'tables':len(copied), 'rows':sum(len(records) for records in expected.values()),
            'all_row_hashes_match':True, 'restored_sessions_revoked':revoke_sessions,
            'hashes':copied}


def verify_business_exports(engine, rows, output):
    """Read immutable revisions from the clone and compare representative outputs."""
    from app.db import Database
    from app.repository import Repository
    from app.tbm_repository import TBMRepository
    from app.assessment_export import build_assessment_xlsx
    from app.tbm_export import build_tbm_pptx
    from scripts.rehearse_business_restore import zip_members
    from scripts.check_tbm_download import checked_pages
    database = Database(engine.url)
    try:
        repository, tbm = Repository(database), TBMRepository(database)
        assessments = sorted(rows.get('assessment_revisions', []),
            key=lambda r:(r['created_at'],r['assessment_id'],r['version']),reverse=True)
        saved = [row for row in assessments if json.loads(row['snapshot_json'])['document_state']=='saved']
        assessment_count = 0
        for index,row in enumerate(saved[:2],1):
            original = json.loads(row['snapshot_json'])
            restored = repository.revision(row['assessment_id'],row['version'])
            if original != restored:raise ValueError('Restored immutable assessment differs')
            payload = build_assessment_xlsx(restored)
            if zip_members(payload) != zip_members(build_assessment_xlsx(original)):
                raise ValueError('Restored assessment output differs')
            with (output/f'assessment-{index}.xlsx').open('xb') as f:f.write(payload)
            assessment_count += 1
        revisions = sorted(rows.get('tbm_preparation_revisions', []),
            key=lambda r:(r['created_at'],r['tbm_id'],r['version']),reverse=True)
        exportable = [row for row in revisions if json.loads(row['snapshot_json']).get('education')]
        tbm_count = 0
        for index,row in enumerate(exportable[:2],1):
            original = json.loads(row['snapshot_json'])
            restored = tbm.get(row['tbm_id'],row['version'])
            if original != restored:raise ValueError('Restored immutable TBM differs')
            file = output/f'tbm-{index}.pptx'
            with file.open('xb') as f:f.write(build_tbm_pptx(restored))
            checked_pages(file,original)
            tbm_count += 1
        return {'representative_assessment_exports':assessment_count,'representative_tbm_exports':tbm_count,
                'assessment_exportable_revisions':len(saved),'tbm_exportable_revisions':len(exportable),
                'outputs_match_immutable_revisions':True,'all_outputs_tested':False}
    finally:database.close()


def verify_schema_copy(source, target):
    from app.schema_contract import observed_table
    left, right = inspect(source), inspect(target)
    names = sorted(left.get_table_names())
    if names != sorted(right.get_table_names()):raise ValueError('Restored table set differs')
    def shape(engine, inspector, name):
        result = observed_table(inspector,name)
        if engine.dialect.name == 'mysql':
            # SQLAlchemy may spell an inherited charset implicitly on one
            # side and explicitly on the other. Compare MySQL's physical
            # column definitions instead of formatting its SQL type string.
            with engine.connect() as c:
                result['columns'] = [dict(row) for row in c.execute(text(
                    'SELECT COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,EXTRA,'
                    'CHARACTER_SET_NAME,COLLATION_NAME,GENERATION_EXPRESSION '
                    'FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=:schema AND TABLE_NAME=:name '
                    'ORDER BY ORDINAL_POSITION'),{'schema':engine.url.database,'name':name}).mappings()]
        return result
    if any(shape(source,left,name) != shape(target,right,name) for name in names):
        raise ValueError('Restored columns, keys, indexes, engine or collation differ')
    return True


def service_databases(config, private, paths, existing):
    """Select this installation, preserving the reviewed optional store DBs."""
    auth = make_url(private['auth_database_url'])
    port = config.get('mysql_port', 3307)
    if (auth.get_backend_name() != 'mysql' or auth.host not in ('127.0.0.1', 'localhost')
            or (auth.port or 3306) != port or auth.query.get('unix_socket')):
        raise ValueError('Account DB must use the same local MySQL endpoint')
    required = {config['mysql_database'], auth.database}
    system = {'mysql', 'sys', 'information_schema', 'performance_schema'}
    if any(not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,64}', name)
           or name.casefold() in system or name.casefold().startswith('risk_restore_') for name in required):
        raise ValueError('Use configured service databases, never system or rehearsal databases')
    # The reviewed optional launcher pins this DB name. A configured TBM app
    # still fails closed if its DB is absent; an installation without that app
    # must not be required to create an unrelated empty TBM database.
    tbm = 'tbm_reference_mvp_1116'
    if paths.get('tbm_integration') is not None:
        if not isinstance(paths['tbm_integration'], dict) or not paths['tbm_integration']:
            raise ValueError('Invalid configured TBM integration')
        required.add(tbm)
    if not required <= existing:
        raise ValueError('A required service database is missing')
    optional = {tbm, 'risk_main_access_1116', 'risk_login_20261116', 'tbm_reference_soak_1116_100'}
    return sorted(required | (existing & optional))


def run(runtime, *, root_env_file=None):
    runtime = private_runtime(runtime)
    private = json.loads((runtime/'private-config.json').read_text(encoding='utf-8-sig'))
    config = json.loads((runtime/'store.json').read_text(encoding='utf-8-sig'))
    paths = json.loads((runtime/'runtime-paths.json').read_text(encoding='utf-8-sig'))
    admin = create_engine(root_url(private,config,root_env_file), hide_parameters=True)
    out = runtime/'recovery-checks'/('complete-'+secrets.token_hex(8))
    out.mkdir(parents=True, exist_ok=False)
    files = [runtime/name for name in ('private-config.json','store.json','runtime-paths.json','team-server.json')]
    if root_env_file is not None:files.append(root_env_file.resolve(strict=True))
    before_config = {str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    report = {'completed':False,'active_database_switched':False,'databases_retained_for_private_review':True,
              'source_writes_requested':False,'databases':[], 'phase':'preflight',
              'scope':'local_configured_service_databases', 'cross_host_transfer_performed':False,
              'source_computer':platform.node()}
    try:
        with admin.connect() as c:
            existing = {row[0] for row in c.execute(text('SHOW DATABASES'))}
            server_uuid = c.execute(text('SELECT @@server_uuid')).scalar_one()
        names = service_databases(config,private,paths,existing)
        report['source_endpoint'] = {'host':admin.url.host, 'port':admin.url.port, 'server_uuid':server_uuid}
        report['source_databases'] = names
        report['tbm_integration_configured'] = paths.get('tbm_integration') is not None
        tag = secrets.token_hex(8)
        for index, source_name in enumerate(names,1):
            target_name = f'risk_restore_all_{tag}_{index}'
            checked_name(target_name, existing)
            require_new_database(admin,target_name)
            source = create_engine(admin.url.set(database=source_name),hide_parameters=True)
            target = None
            try:
                report['phase'] = 'capture'
                metadata, rows = capture(source)
                source_hash = {name:hashes(records) for name,records in rows.items()}
                # A dependent FK may reference a UNIQUE INDEX rather than a
                # table-level constraint. Build each parent's indexes first.
                schema = []
                for table in metadata.sorted_tables:
                    schema.append(str(CreateTable(table).compile(dialect=source.dialect)))
                    schema.extend(str(CreateIndex(index).compile(dialect=source.dialect)) for index in table.indexes)
                backup = out/f'database-{index}.json'
                with backup.open('x',encoding='utf-8') as f:
                    json.dump({'database':source_name,'source_endpoint':report['source_endpoint'],
                        'source_computer':report['source_computer'],'schema':schema,
                        'rows':{name:[{k:pack(v) for k,v in row.items()} for row in records]
                                for name,records in rows.items()},'hashes':source_hash},f,ensure_ascii=False)
                loaded = json.loads(backup.read_text(encoding='utf-8'))
                restored_rows = {name:[{k:unpack(v) for k,v in row.items()} for row in records]
                                 for name,records in loaded['rows'].items()}
                if {name:hashes(records) for name,records in restored_rows.items()} != source_hash:
                    raise ValueError('Backup file round-trip differs')
                report['phase'] = 'create_new_target'
                # Validated identifier, CREATE without IF NOT EXISTS, no DROP/USE.
                with admin.begin() as c:
                    c.exec_driver_sql(f'CREATE DATABASE `{target_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin')
                target = create_engine(admin.url.set(database=target_name),hide_parameters=True)
                report['phase'] = 'restore'
                result = restore_new(target,metadata,restored_rows,'service_sessions' in rows,loaded['schema'])
                result['schema_columns_keys_indexes_engine_collation_match'] = verify_schema_copy(source,target)
                if source_name == config['mysql_database']:
                    result['representative_outputs'] = verify_business_exports(target,restored_rows,out)
                _, after = capture(source)
                if {name:hashes(records) for name,records in after.items()} != source_hash:
                    raise ValueError('Source changed concurrently; do not certify an unchanged source')
                result.update(target_database=target_name, source_database=source_name,
                              source_rows_unchanged=True, backup_sha256=hashlib.sha256(backup.read_bytes()).hexdigest())
                report['databases'].append(result)
            finally:
                if target is not None:target.dispose()
                source.dispose()
        if before_config != {str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}:
            raise ValueError('Runtime configuration changed')
        report.update(completed=True,phase='complete',runtime_config_unchanged=True,
                      checked_at_utc=datetime.now(timezone.utc).isoformat())
        return report
    except Exception as exc:
        report['error_type'] = type(exc).__name__
        report['error_frames'] = [{'file':Path(frame.filename).name,'line':frame.lineno}
                                  for frame in traceback.extract_tb(exc.__traceback__)[-5:]]
        original = getattr(exc,'orig',None)
        if original and original.args and type(original.args[0]) is int:
            report['mysql_error_code'] = original.args[0]
        raise
    finally:
        (out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        admin.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir',required=True,type=Path)
    parser.add_argument('--root-env-file',type=Path,
                        help='Existing local MySQL .env matching this runtime endpoint; no secrets in arguments')
    args = parser.parse_args()
    try:
        report = run(args.runtime_dir,root_env_file=args.root_env_file)
    except Exception:
        print(json.dumps({'completed':False,'private_details_redacted':True,
                          'message':'Inspect the private recovery-checks verification file; no existing DB was reset'}))
        return 2
    print(json.dumps({'completed':True,'databases':len(report['databases']),
        'tables':sum(d['tables'] for d in report['databases']),
        'all_row_hashes_match':True,'restored_sessions_revoked':True,'active_database_switched':False,
        'source_computer':report['source_computer'],'cross_host_transfer_performed':False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
