"""Read-only schema inventory after strict validation; never a migration generator."""
import hashlib
import json

from sqlalchemy import UniqueConstraint, inspect, select

from . import tables as core, tbm_schema, field_observations
from .access_store import metadata as access_metadata
from .schema_validation import verify_schema, verify_table_shapes

CONTRACT = 'safemate-schema-contract-v1'
LOGICAL_LINKS = [
    {'from': 'access.service_work_items.payload_json', 'to': 'business.assessment_revisions',
     'key': 'assessment_id + assessment_version', 'enforcement': 'application_revision_lookup'},
    {'from': 'access.service_attempt_links', 'to': 'business.assessment_revisions',
     'key': 'assessment_id + assessment_version', 'enforcement': 'application_revision_lookup'},
    {'from': 'access.service_notifications', 'to': 'business.assessment_revisions',
     'key': 'assessment_id + assessment_version', 'enforcement': 'application_revision_lookup'},
    {'from': 'business.tbm_preparation_revisions.snapshot_json', 'to': 'business.assessment_revisions',
     'key': 'input.assessment_reference.assessment_id + version', 'enforcement': 'application_revision_lookup'},
    {'from': 'access.service_work_items.payload_json (tbm_delivery)', 'to': 'business.tbm_preparation_revisions',
     'key': 'tbm_id + tbm_version', 'enforcement': 'application_revision_lookup'},
]


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def declared_table(table, dialect):
    return {
        'name': table.name,
        'columns': [{'name': c.name, 'type': str(c.type.compile(dialect=dialect)),
                     'nullable': c.nullable} for c in table.c],
        'primary_key': [c.name for c in table.primary_key.columns],
        'foreign_keys': sorted([
            {'columns': [e.parent.name for e in fk.elements],
             'table': fk.elements[0].column.table.name,
             'referred_columns': [e.column.name for e in fk.elements]}
            for fk in table.foreign_key_constraints], key=lambda x: json.dumps(x, sort_keys=True)),
        'unique_constraints': sorted([list(uc.columns.keys()) for uc in table.constraints
                                      if isinstance(uc, UniqueConstraint)]),
        'indexes': sorted([{'name': i.name, 'columns': list(i.columns.keys()), 'unique': bool(i.unique)}
                           for i in table.indexes], key=lambda x: x['name']),
    }


def observed_table(inspector, name):
    dialect = inspector.bind.dialect
    options = inspector.get_table_options(name) if dialect.name == 'mysql' else {}
    return {
        'name': name,
        'columns': [{'name': c['name'], 'type': str(c['type'].compile(dialect=dialect)),
                     'nullable': bool(c['nullable'])} for c in inspector.get_columns(name)],
        'primary_key': inspector.get_pk_constraint(name).get('constrained_columns') or [],
        'foreign_keys': sorted([
            {'columns': fk['constrained_columns'], 'table': fk['referred_table'],
             'referred_columns': fk['referred_columns']}
            for fk in inspector.get_foreign_keys(name)], key=lambda x: json.dumps(x, sort_keys=True)),
        'unique_constraints': sorted([u['column_names'] for u in inspector.get_unique_constraints(name)]),
        'indexes': sorted([{'name': i['name'], 'columns': i['column_names'], 'unique': bool(i['unique'])}
                           for i in inspector.get_indexes(name)], key=lambda x: x['name']),
        'engine': options.get('mysql_engine'), 'collation': options.get('mysql_collate'),
    }


def database_contract(connection, tables):
    inspector = inspect(connection)
    declared = [declared_table(tables[name], connection.dialect) for name in sorted(tables)]
    observed = [observed_table(inspector, name) for name in sorted(tables)]
    return {'dialect': connection.dialect.name, 'tables': declared, 'observed_tables': observed,
            'table_count': len(tables), 'declared_shape_sha256': fingerprint(declared),
            'observed_shape_sha256': fingerprint(observed)}


def audit(business_db, access_store):
    """Read structure/version metadata only, fail before output for incompatible DBs."""
    if business_db.engine.url == access_store.engine.url:
        raise ValueError('Business and account storage must be separate.')
    with business_db.engine.connect() as business, access_store.engine.connect() as access:
        business_db.validate_server(business)
        verify_schema(business)
        versions = sorted(business.execute(select(core.schema_versions.c.version)).scalars())
        if versions != [core.SCHEMA_VERSION]:
            raise RuntimeError('Core schema version is incompatible.')
        present = set(inspect(business).get_table_names())
        has_tbm = tbm_schema.NAMES <= present
        has_observations = field_observations.observations.name in present
        table_map = dict(core.metadata.tables)
        if has_tbm:
            table_map.update(tbm_schema.metadata.tables)
        if has_observations:
            table_map.update(field_observations.metadata.tables)
        if set(inspect(access).get_table_names()) != set(access_metadata.tables):
            raise RuntimeError('Account schema is incomplete or contains unexpected tables.')
        verify_table_shapes(access, access_metadata.tables, set(access_metadata.tables))
        databases = {'business': database_contract(business, table_map),
                     'access': database_contract(access, access_metadata.tables)}
    # These are schema descriptions, not inferred SQL foreign-key guarantees.
    return {'contract': CONTRACT, 'verified': True, 'database_writes_requested': False,
        'business_rows_read': False, 'credentials_included': False,
        'versions': {'core': core.SCHEMA_VERSION,
                     'tbm': tbm_schema.EXTENSION_VERSION if has_tbm else None,
                     'account': None, 'account_version_basis': 'shape_fingerprint_no_numeric_version_table'},
        'extensions': {'tbm': has_tbm, 'field_observations': has_observations},
        'databases': databases, 'logical_links': LOGICAL_LINKS,
        'logical_links_are_foreign_keys': False, 'business_link_rows_validated': False,
        'validation_scope': ['table_set', 'columns', 'column_types', 'nullability', 'primary_keys',
                             'foreign_key_columns_and_targets', 'required_unique_constraints',
                             'required_indexes', 'mysql_engine_and_collation', 'core_and_tbm_version'],
        'not_validated': ['CHECK expressions', 'DEFAULT clauses', 'foreign key delete/update actions',
                          'extra indexes/unique constraints', 'stored JSON payload schema', 'business row links',
                          'concurrent DDL changes during inspection'],
        'shape_sha256': fingerprint(databases)}


def render_markdown(report):
    lines = ['# 실행 DB 구조 대조', '',
        '구조 검사 통과 후 생성한 명세입니다. 업무 행·개인정보·비밀번호를 읽거나 출력하지 않습니다.', '',
        f"계약: `{report['contract']}` · 전체 구조 지문: `{report['shape_sha256']}`", '',
        f"코어 버전: {report['versions']['core']} · TBM 확장: {report['versions']['tbm']} · "
        '계정 DB: 별도 숫자 버전 표가 없어 구조 지문으로 구분.', '',
        'JSON 내부 참조와 DB 간 참조는 응용 계층에서 검사합니다. 아래 관계도는 물리 FK만 표시합니다.', '']
    for label, database in report['databases'].items():
        lines += [f'## {label} DB', '', f"테이블 {database['table_count']}개 · "
                  f"관측 구조 지문 `{database['observed_shape_sha256']}`", '', '```mermaid', 'flowchart LR']
        for table in database['tables']:
            lines.append(f"  {table['name']}[\"{table['name']}\"]")
        for table in database['tables']:
            for fk in table['foreign_keys']:
                lines.append(f"  {table['name']} -->|{', '.join(fk['columns'])}| {fk['table']}")
        lines += ['```', '']
        for table in database['tables']:
            lines += [f"### {table['name']}", '', '|필드|SQL 자료형|NULL|키|', '|---|---|---|---|']
            fk_columns = {c for fk in table['foreign_keys'] for c in fk['columns']}
            for col in table['columns']:
                keys = [k for k, present in [('PK', col['name'] in table['primary_key']),
                                             ('FK', col['name'] in fk_columns)] if present]
                lines.append(f"|{col['name']}|{col['type']}|{'허용' if col['nullable'] else '불가'}|{', '.join(keys)}|")
            for fk in table['foreign_keys']:
                lines += ['', f"FK: `({', '.join(fk['columns'])})` → `{fk['table']}({', '.join(fk['referred_columns'])})`"]
            if table['unique_constraints']:
                lines += ['', 'UNIQUE: '+ '; '.join('`('+', '.join(u)+')`' for u in table['unique_constraints'])]
            if table['indexes']:
                lines += ['', 'INDEX: '+ '; '.join(f"`{i['name']}({', '.join(i['columns'])})`" for i in table['indexes'])]
            lines.append('')
    lines += ['## 응용 계층 참조', '', '|저장 위치|참조 대상|키|', '|---|---|---|']
    for link in report['logical_links']:
        lines.append(f"|{link['from']}|{link['to']}|{link['key']}|")
    lines += ['', '## 검사 범위 밖', '',
              '다음 항목을 검사하거나 보장하지 않습니다: '+', '.join(report['not_validated'])+'.', '',
              '이 도구는 스키마 초기화·변경·복구를 수행하지 않습니다. 팀 ERD 확정 및 이관 승인과 구분합니다.', '']
    return '\n'.join(lines)
