"""Fail-closed schema verification before marking a database ready.

This is not a migration generator. Existing unexpected structures require an
explicit reviewed migration; create_all() must not silently bless them as v2.
"""
from sqlalchemy import inspect, UniqueConstraint
from .tables import metadata


def verify_schema(connection, *, allow_partial=False):
    from .tbm_schema import NAMES, verify_extension
    from .field_observations import observations, verify as verify_observations
    present = set(inspect(connection).get_table_names())
    expected = set(metadata.tables)
    if present - expected - NAMES - {observations.name}:
        raise RuntimeError('Unexpected tables in the dedicated backend database; no schema is modified.')
    result = verify_table_shapes(connection, metadata.tables, present & expected,
                                 allow_partial=allow_partial)
    verify_extension(connection, allow_absent=True, allow_partial=allow_partial)
    if observations.name in present:
        verify_observations(connection)
    return result


def verify_table_shapes(connection, expected_tables, present, *, allow_partial=False):
    """Shared strict structural validation, without creating or altering tables."""
    inspector = inspect(connection)
    expected = set(expected_tables)
    if not allow_partial and expected - present:
        raise RuntimeError('Backend tables are missing; run the explicit schema initialization.')
    for name in sorted(present & expected):
        table = expected_tables[name]
        actual = {c['name']: c for c in inspector.get_columns(name)}
        if set(actual) != set(table.c.keys()):
            raise RuntimeError(f'Schema mismatch: {name} columns. No automatic alteration is allowed.')
        for col in table.c:
            got = actual[col.name]
            required_type = str(col.type.compile(dialect=connection.dialect)).upper()
            actual_type = str(got['type'].compile(dialect=connection.dialect)).upper()
            # MySQL 8.4 reflects the inherited column collation in the type.
            # Only the required binary collation is equivalent; reject others.
            if connection.dialect.name == 'mysql' and ' COLLATE ' not in required_type:
                actual_type = actual_type.removesuffix(' COLLATE UTF8MB4_0900_BIN')
            # MySQL reflection can add display width to integers; it is not storage width.
            import re
            actual_type = re.sub(r'\b(INTEGER|INT)\(\d+\)', 'INTEGER', actual_type)
            required_type = required_type.replace('INT(', 'INTEGER(')
            if actual_type != required_type or bool(got['nullable']) != bool(col.nullable):
                raise RuntimeError(f'Schema mismatch: {name}.{col.name} type/nullability.')
        pk = inspector.get_pk_constraint(name).get('constrained_columns') or []
        if pk != [c.name for c in table.primary_key.columns]:
            raise RuntimeError(f'Schema mismatch: {name} primary key.')
        foreign = {(tuple(x['constrained_columns']), x['referred_table'], tuple(x['referred_columns']))
                   for x in inspector.get_foreign_keys(name)}
        required = {(tuple(c.parent.name for c in fk.elements), fk.elements[0].column.table.name,
                     tuple(c.column.name for c in fk.elements)) for fk in table.foreign_key_constraints}
        if foreign != required:
            raise RuntimeError(f'Schema mismatch: {name} foreign keys.')
        unique = {tuple(x['column_names']) for x in inspector.get_unique_constraints(name)}
        required_unique = {tuple(c.name for c in uc.columns)
                           for uc in table.constraints if isinstance(uc, UniqueConstraint)}
        if not required_unique <= unique:
            raise RuntimeError(f'Schema mismatch: {name} unique constraints.')
        indexes = {x['name']: tuple(x['column_names']) for x in inspector.get_indexes(name)}
        if any(indexes.get(i.name) != tuple(c.name for c in i.columns) for i in table.indexes):
            raise RuntimeError(f'Schema mismatch: {name} indexes.')
        if connection.dialect.name == 'mysql':
            options = inspector.get_table_options(name)
            if options.get('mysql_engine', '').lower() != 'innodb':
                raise RuntimeError(f'Schema mismatch: {name} must use InnoDB.')
            if options.get('mysql_collate') != 'utf8mb4_0900_bin':
                raise RuntimeError(f'Schema mismatch: {name} must use the case-sensitive utf8mb4 collation.')
    return {'tables_verified': len(present & expected)}
