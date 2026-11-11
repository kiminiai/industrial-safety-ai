"""Optional TBM preparation schema, explicitly initialized after core MySQL v2.

No web request runs DDL. Existing core tables/versions/data are never altered.
The feature is disabled until the operator applies and verifies this extension.
"""
from sqlalchemy import (MetaData, Table, Column, String, Integer, ForeignKey,
                        ForeignKeyConstraint, CheckConstraint, Index, select, inspect, insert)
from . import tables as core

EXTENSION_VERSION = 1
metadata = MetaData(naming_convention=core.metadata.naming_convention)
OPTS = core.OPTS

versions = Table('tbm_extension_versions', metadata,
    Column('version', Integer, primary_key=True, autoincrement=False),
    Column('applied_at', String(40), nullable=False), **OPTS)
preparations = Table('tbm_preparations', metadata,
    Column('tbm_id', String(120), primary_key=True),
    Column('site_id', String(120), ForeignKey(core.sites.c.site_id), nullable=False),
    Column('title', String(300), nullable=False),
    Column('work_date', String(10), nullable=False),
    Column('version', Integer, nullable=False),
    Column('created_at', String(40), nullable=False),
    Column('updated_at', String(40), nullable=False),
    Column('snapshot_json', core.BIG, nullable=False),
    Column('snapshot_sha256', String(64), nullable=False),
    CheckConstraint('version>=1', name='ck_tbm_preparation_version'), **OPTS)
revisions = Table('tbm_preparation_revisions', metadata,
    Column('tbm_id', String(120), ForeignKey(preparations.c.tbm_id), primary_key=True),
    Column('version', Integer, primary_key=True, autoincrement=False),
    Column('snapshot_json', core.BIG, nullable=False),
    Column('snapshot_sha256', String(64), nullable=False),
    Column('created_at', String(40), nullable=False), **OPTS)
requests = Table('tbm_preparation_requests', metadata,
    Column('scope', String(160), primary_key=True),
    Column('request_key', String(100), primary_key=True),
    Column('request_sha256', String(64), nullable=False),
    Column('tbm_id', String(120), nullable=False),
    Column('version', Integer, nullable=False),
    Column('created_at', String(40), nullable=False),
    ForeignKeyConstraint(['tbm_id', 'version'], [revisions.c.tbm_id, revisions.c.version]), **OPTS)
Index('idx_tbm_site_date', preparations.c.site_id, preparations.c.work_date, preparations.c.tbm_id)
Index('idx_tbm_updated', preparations.c.updated_at, preparations.c.tbm_id)
NAMES = frozenset(metadata.tables)


def installed(connection) -> bool:
    return bool(NAMES.intersection(inspect(connection).get_table_names()))


def verify_extension(connection, *, allow_absent=True, allow_partial=False):
    from .schema_validation import verify_table_shapes
    present = NAMES.intersection(inspect(connection).get_table_names())
    if not present and allow_absent:
        return False
    if not allow_partial and present != NAMES:
        raise RuntimeError('TBM preparation schema is missing; run python -m app.tbm_schema init.')
    verify_table_shapes(connection, metadata.tables, present, allow_partial=allow_partial)
    if versions.name in present:
        values = list(connection.execute(select(versions.c.version)).scalars())
        if values != [EXTENSION_VERSION] and not (allow_partial and not values):
            raise RuntimeError('TBM extension version is incompatible or incomplete.')
    return present == NAMES


def check_ready(db, *, deep=False):
    with db.engine.connect() as connection:
        if deep:
            verify_extension(connection, allow_absent=False)
        else:
            if list(connection.execute(select(versions.c.version)).scalars()) != [EXTENSION_VERSION]:
                raise RuntimeError('TBM preparation schema is not ready.')


def initialize(db):
    """Create only these four new tables; resume compatible partial DDL safely.

    MySQL DDL cannot be rolled back. The version marker is written last. A
    partially-created extension is rejected by app startup until init succeeds.
    """
    from .db import now
    from .schema_validation import verify_table_shapes
    with db.engine.connect() as connection:
        db.validate_server(connection)
        locked = False
        try:
            if db.dialect == 'mysql':
                locked = connection.exec_driver_sql("SELECT GET_LOCK('kimjangjeon_schema_v2', 15)").scalar() == 1
                if not locked:
                    raise RuntimeError('Schema initialization lock unavailable.')
            connection.commit()
            present = set(inspect(connection).get_table_names())
            from .field_observations import observations, verify as verify_observations
            if present - set(core.metadata.tables) - NAMES - {observations.name}:
                raise RuntimeError('Unexpected tables; TBM schema is not modified.')
            if observations.name in present:
                verify_observations(connection)
            verify_table_shapes(connection, core.metadata.tables, present & set(core.metadata.tables))
            if list(connection.execute(select(core.schema_versions.c.version)).scalars()) != [core.SCHEMA_VERSION]:
                raise RuntimeError('Initialize and verify the current core database first.')
            verify_extension(connection, allow_absent=True, allow_partial=True)
            connection.commit()
            metadata.create_all(connection)
            connection.commit()
            with connection.begin():
                old = list(connection.execute(select(versions.c.version)).scalars())
                if not old:
                    connection.execute(insert(versions).values(version=EXTENSION_VERSION, applied_at=now()))
                elif old != [EXTENSION_VERSION]:
                    raise RuntimeError('Unsupported TBM extension version.')
            verify_extension(connection, allow_absent=False)
            connection.commit()
        finally:
            if locked:
                connection.exec_driver_sql("SELECT RELEASE_LOCK('kimjangjeon_schema_v2')")
                connection.commit()
    return {'extension': 'tbm_preparation', 'version': EXTENSION_VERSION,
            'tables': sorted(NAMES), 'core_schema_version': core.SCHEMA_VERSION,
            'storage': 'sqlite_offline_test' if db.is_test else 'mysql'}


def schema_sql():
    from sqlalchemy.schema import CreateTable, CreateIndex
    from sqlalchemy.dialects.mysql import dialect
    pieces = ['-- TBM preparation extension v1; execute via python -m app.tbm_schema init.']
    for table in metadata.sorted_tables:
        pieces.append(str(CreateTable(table).compile(dialect=dialect())).strip() + ';')
        for index in sorted(table.indexes, key=lambda x: x.name):
            pieces.append(str(CreateIndex(index).compile(dialect=dialect())).strip() + ';')
    return '\n\n'.join(pieces) + '\n'


def main():
    import argparse
    import json
    from sqlalchemy.exc import SQLAlchemyError
    from .db import Database, database_url_from_env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['init', 'check', 'schema-sql'])
    args = parser.parse_args()
    if args.command == 'schema-sql':
        print(schema_sql(), end='')
        return
    db = None
    try:
        db = Database(database_url_from_env())
        if args.command == 'init':
            result = initialize(db)
        else:
            db.check_ready(deep=True)
            check_ready(db, deep=True)
            result = {'extension': 'tbm_preparation', 'ready': True}
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, RuntimeError, SQLAlchemyError, ModuleNotFoundError):
        parser.exit(2, 'TBM schema operation failed; check the private DB configuration and schema.\n')
    finally:
        if db is not None:
            db.close()


if __name__ == '__main__':
    main()
