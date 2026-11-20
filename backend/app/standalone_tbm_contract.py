"""Offline declarations for read-only inspection; never import/create the TBM app."""
import hashlib
import re

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, inspect
from sqlalchemy.dialects.mysql import DATETIME, LONGTEXT

from .schema_contract import declared_table, observed_table, fingerprint

SCHEMA_SOURCE_SHA256 = '4ddeefa2428b6c5d7c0fbd7e59977fc88fc41439dd372d3875104c2352960585'


def verify_source(source):
    start = source.index('    metadata = MetaData()')
    end = source.index('    metadata.create_all(engine)', start)
    if hashlib.sha256(source[start:end].encode('utf-8')).hexdigest() != SCHEMA_SOURCE_SHA256:
        raise ValueError('TBM schema declaration changed; review the contract before inspection.')


def declarations():
    metadata = MetaData()
    snapshot = lambda: Column('snapshot', Text().with_variant(LONGTEXT(), 'mysql'), nullable=False)
    Table('tbm_mvp_documents', metadata, Column('id', String(36), primary_key=True),
          Column('version', Integer, nullable=False))
    Table('tbm_mvp_revisions', metadata, Column('id', String(36), primary_key=True),
          Column('version', Integer, primary_key=True),
          Column('request_id', String(80), unique=True, nullable=False),
          Column('payload_hash', String(64), nullable=False), snapshot())
    for name in ('tbm_mvp_previews', 'tbm_mvp_intakes'):
        Table(name, metadata, Column('id', String(36), primary_key=True), snapshot())
    Table('tbm_mvp_intake_replies', metadata, Column('parent_id', String(36), primary_key=True),
          Column('answer_hash', String(64), nullable=False), snapshot())
    Table('tbm_mvp_document_state', metadata, Column('document_id', String(36), primary_key=True),
          *[Column(name, DateTime().with_variant(DATETIME(fsp=6), 'mysql'), nullable=True)
            for name in ('created_at', 'last_saved_at', 'archived_at')])
    return metadata


def _type(value):
    # Reflected column collation is reported separately, not an added SQL type.
    value = value.upper().split(' COLLATE ')[0]
    value = re.sub(r'\b(?:INT|INTEGER)(?:\(\d+\))?\b', 'INTEGER', value)
    return value


def verify_shapes(observed, expected):
    if {t['name'] for t in observed} != {t['name'] for t in expected}:
        raise RuntimeError('Standalone TBM table set differs; no repair attempted.')
    by_name = {t['name']: t for t in observed}
    for required in expected:
        actual = by_name[required['name']]
        for field in ('primary_key', 'foreign_keys'):
            if actual[field] != required[field]:
                raise RuntimeError('Standalone TBM key contract differs.')
        if not all(u in actual['unique_constraints'] for u in required['unique_constraints']):
            raise RuntimeError('Standalone TBM required unique constraint missing.')
        columns = lambda table: [(c['name'], _type(c['type']), c['nullable']) for c in table['columns']]
        if columns(actual) != columns(required):
            raise RuntimeError('Standalone TBM column/type/nullability contract differs.')


def audit(connection, source):
    verify_source(source)
    if connection.dialect.name != 'mysql':
        raise ValueError('Inspect the existing dedicated MySQL database only.')
    inspector = inspect(connection)
    tables = declarations().tables
    if set(inspector.get_table_names()) != set(tables):
        raise RuntimeError('Standalone TBM table set differs; no repair attempted.')
    observed = [observed_table(inspector, name) for name in sorted(tables)]
    expected = [declared_table(tables[name], connection.dialect) for name in sorted(tables)]
    verify_shapes(observed, expected)
    if any((t['engine'] or '').lower() != 'innodb' for t in observed):
        raise RuntimeError('Standalone TBM requires InnoDB.')
    return {'verified': True, 'table_count': len(tables), 'tables': observed,
            'observed_shape_sha256': fingerprint(observed),
            'source_schema_sha256': SCHEMA_SOURCE_SHA256,
            'database_writes_requested': False, 'business_rows_read': False,
            'validated': ['table_set', 'ordered_columns', 'types_lengths_precision', 'nullability',
                          'ordered_primary_keys', 'foreign_keys', 'required_unique_constraints', 'InnoDB'],
            'not_validated': ['collation semantics', 'defaults', 'CHECK expressions', 'extra unique/index constraints',
                              'business rows', 'JSON links', 'concurrent DDL', 'numeric version (absent)']}
