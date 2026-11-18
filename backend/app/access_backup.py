"""Offline backup/restore for the separate access DB; never overwrite existing data."""
import hashlib
import json
from sqlalchemy import select,insert,func,UniqueConstraint
from .access_store import metadata


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def snapshot(store):
    store.check_ready()
    with store.engine.begin() as c:
        tables={table.name:[dict(row) for row in c.execute(select(table).order_by(*table.primary_key.columns)).mappings()]
                for table in metadata.sorted_tables}
    data={'format':'service-access-v2','source_database':store.engine.url.database,'tables':tables}
    return {**data,'sha256':digest(data)}


def validate(data):
    if not isinstance(data,dict) or set(data)!={'format','source_database','tables','sha256'}:
        raise ValueError('Unsupported backup envelope')
    if data['format']!='service-access-v2' or not isinstance(data['source_database'],str):
        raise ValueError('Unsupported backup version')
    if data['sha256']!=digest({k:v for k,v in data.items() if k!='sha256'}):raise ValueError('Backup checksum differs')
    tables=data['tables']
    expected=set(metadata.tables)
    optional={'service_tbm_input_drafts','service_step_events','service_event_context',
              'service_kpi_packets','service_attempt_links','service_work_items','service_work_events'}
    if not isinstance(tables,dict) or not expected-optional <= set(tables) <= expected:
        raise ValueError('Backup tables differ')
    # Older v2 backups predate drafts/events. Verify their original checksum,
    # then restore absent optional tables as empty rather than inventing history.
    tables={**tables,**{name:tables.get(name,[]) for name in optional}}
    for table in metadata.sorted_tables:
        rows=tables[table.name]
        if not isinstance(rows,list):raise ValueError('Invalid rows')
        for row in rows:
            if not isinstance(row,dict) or set(row)!=set(table.c.keys()):raise ValueError('Backup columns differ')
            for col in table.c:
                value=row[col.name]
                if value is None:
                    if not col.nullable:raise ValueError('Null required value')
                elif type(value) is not col.type.python_type:raise ValueError('Invalid value type')
                elif isinstance(value,str) and getattr(col.type,'length',None) and len(value)>col.type.length:
                    raise ValueError('Value exceeds column length')
        keys=[tuple(c.name for c in table.primary_key.columns)]
        keys += [tuple(c.name for c in constraint.columns) for constraint in table.constraints if isinstance(constraint,UniqueConstraint)]
        for key in keys:
            # SQL UNIQUE permits repeated keys containing NULL (unsubmitted
            # requests have no assessment yet). Primary keys cannot be NULL.
            values=[tuple(row[k] for k in key) for row in rows if all(row[k] is not None for k in key)]
            if len(set(values))!=len(values):raise ValueError('Duplicate key in backup')
        for fk in table.foreign_key_constraints:
            target=fk.elements[0].column.table.name
            allowed={tuple(row[e.column.name] for e in fk.elements) for row in tables[target]}
            if any(tuple(row[e.parent.name] for e in fk.elements) not in allowed for row in rows
                   if all(row[e.parent.name] is not None for e in fk.elements)):
                raise ValueError('Missing referenced row')
    if any(row['role'] not in ('admin','worker','developer') or row['active'] not in (0,1) for row in tables['service_users']):
        raise ValueError('Invalid access role')
    return tables


def restore_empty(store,data):
    tables=validate(data);store.check_ready()
    if store.engine.url.database==data['source_database']:raise ValueError('Use a separate empty target database')
    with store.engine.begin() as c:
        if any(c.execute(select(func.count()).select_from(t)).scalar() for t in metadata.sorted_tables):
            raise ValueError('Target must be completely empty; no overwrite is supported')
        for table in metadata.sorted_tables:
            rows=[dict(row) for row in tables[table.name]]
            # Restoring old opaque sessions must not re-enable previously issued access.
            if table.name=='service_sessions':
                for row in rows:row['revoked']=1
            if rows:c.execute(insert(table),rows)
    return {'restored':True,'sessions_revoked':True,'tables':{name:len(rows) for name,rows in tables.items()}}
