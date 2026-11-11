"""Paired field observations linked to an immutable assessment revision."""
import csv
import io
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Query, Response
from pydantic import Field, model_validator
from sqlalchemy import (Column, ForeignKeyConstraint, Index, Integer, MetaData, String,
                        Table, insert, inspect, select, update)

from . import tables as core
from .assessment_csv import safe_cell
from .db import acquire_operation_lock, now
from .errors import DomainError
from .models import StrictModel

metadata = MetaData(naming_convention=core.metadata.naming_convention)
observations = Table('field_observations', metadata,
    Column('observation_id', String(36), primary_key=True),
    Column('assessment_id', String(120), nullable=False),
    Column('assessment_version', Integer, nullable=False),
    Column('version', Integer, nullable=False),
    Column('protocol', String(100), nullable=False),
    Column('scenario', String(30), nullable=False),
    Column('payload_json', core.BIG, nullable=False),
    Column('created_at', String(40), nullable=False),
    Column('updated_at', String(40), nullable=False),
    ForeignKeyConstraint(['assessment_id','assessment_version'],
                         [core.assessment_revisions.c.assessment_id, core.assessment_revisions.c.version]),
    **core.OPTS)
Index('idx_observation_revision', observations.c.assessment_id, observations.c.assessment_version)
Index('idx_observation_protocol', observations.c.protocol, observations.c.scenario)

Scenario = Literal['shelf_inventory', 'handcart', 'rolltainer']
SCENARIOS = {'shelf_inventory':'선반 재고 정리', 'handcart':'수동 대차 운반', 'rolltainer':'롤테이너 운반·적재'}
OUTCOMES = {'pending':'미기록', 'completed':'완료', 'stopped':'중단'}
ORDERS = {'manual_first':'기존 방식 먼저','assisted_first':'SafeMate 먼저','unrecorded':'미기록'}
Code = Annotated[str, Field(min_length=1, max_length=100)]
Count = Annotated[int, Field(strict=True, ge=0, le=10000)]


class MethodObservation(StrictModel):
    outcome: Literal['pending', 'completed', 'stopped'] = 'pending'
    seconds: Annotated[float, Field(strict=True, gt=0, le=604800)] | None = None
    rework_requests: Count | None = None
    missed_risks: Count | None = None
    unsuitable_measures: Count | None = None


class Observation(StrictModel):
    protocol: Code
    participant: Code
    scenario: Scenario
    conditions: Annotated[str, Field(min_length=1, max_length=3000)]
    order: Literal['manual_first','assisted_first','unrecorded'] = 'unrecorded'
    baseline_reference: Annotated[str, Field(max_length=300)] = ''
    reviewer: Annotated[str, Field(max_length=100)] = ''
    notes: Annotated[str, Field(max_length=4000)] = ''
    manual: MethodObservation
    assisted: MethodObservation

    @model_validator(mode='after')
    def check_review(self):
        for method in (self.manual,self.assisted):
            if (method.missed_risks is not None or method.unsuitable_measures is not None) and not self.reviewer:
                raise ValueError('Quality counts need a reviewer code.')
        if self.manual.outcome == 'completed' and not self.baseline_reference:
            raise ValueError('Identify the observed baseline result.')
        return self


class ObservationWrite(StrictModel):
    expected_version: Annotated[int, Field(strict=True, ge=0, le=2147483646)]
    observation: Observation


def comparison(value):
    paired = value.manual.outcome == value.assisted.outcome == 'completed'
    result = {}
    for metric in ('seconds','rework_requests','missed_risks','unsuitable_measures'):
        baseline, assisted = getattr(value.manual,metric), getattr(value.assisted,metric)
        result[metric] = round(assisted-baseline, 4) if paired and baseline is not None and assisted is not None else None
    return result


def installed(conn):
    return inspect(conn).has_table(observations.name)


def verify(conn):
    if installed(conn):
        from .schema_validation import verify_table_shapes
        verify_table_shapes(conn, metadata.tables, {observations.name})


def initialize(db):
    db.check_ready(deep=True)
    with db.engine.begin() as conn:
        locked = conn.dialect.name == 'mysql'
        if locked and conn.exec_driver_sql("SELECT GET_LOCK('kimjangjeon_schema_v2', 15)").scalar() != 1:
            raise RuntimeError('Schema initialization lock unavailable.')
        try:
            metadata.create_all(conn)
            verify(conn)
        finally:
            if locked: conn.exec_driver_sql("SELECT RELEASE_LOCK('kimjangjeon_schema_v2')")


def view(row):
    value = Observation.model_validate_json(row['payload_json'])
    return {**{k:row[k] for k in ('observation_id','assessment_id','assessment_version','version','created_at','updated_at')},
            'observation':value.model_dump(), 'difference':comparison(value)}


def require_saved(connection, aid, version):
    table = core.assessment_revisions
    row = connection.execute(select(table.c.snapshot_json).where(table.c.assessment_id==aid, table.c.version==version)).fetchone()
    if not row: raise DomainError('NOT_FOUND', '해당 평가표 버전을 찾을 수 없습니다.', 404)
    if json.loads(row['snapshot_json'])['document_state'] != 'saved':
        raise DomainError('OBSERVATION_NEEDS_SAVED', '관찰 기록에는 검토 후 저장한 평가표 버전을 선택해 주세요.', 422)


def install_routes(api, db, enabled):
    def require_enabled():
        if not enabled(): raise DomainError('OBSERVATIONS_UNAVAILABLE', '관찰 기록 저장소를 준비해 주세요.', 503)

    path = '/assessments/{aid}/revisions/{version}/observations'
    @api.get(path)
    def list_records(aid:str, version:int, limit:int=Query(30,ge=1,le=100), offset:int=Query(0,ge=0,le=100000)):
        require_enabled()
        with db.session() as connection:
            require_saved(connection,aid,version)
            rows = connection.execute(select(observations).where(observations.c.assessment_id==aid,
                observations.c.assessment_version==version).order_by(observations.c.created_at.desc(),observations.c.observation_id)
                .limit(limit+1).offset(offset)).fetchall()
        return {'items':[view(row) for row in rows[:limit]], 'has_more':len(rows)>limit}

    @api.put(path+'/{oid}')
    def save(aid:str, version:int, oid:UUID, data:ObservationWrite):
        require_enabled()
        identifier = str(oid)
        value = data.observation
        payload = json.dumps(value.model_dump(), sort_keys=True, ensure_ascii=False, separators=(',',':'))
        with db.session(write=True) as connection:
            require_saved(connection,aid,version)
            acquire_operation_lock(connection, 'field-observation:'+identifier)
            query = select(observations).where(observations.c.observation_id==identifier)
            old = connection.execute(query.with_for_update()).fetchone()
            if old:
                if (aid,version) != (old['assessment_id'],old['assessment_version']):
                    raise DomainError('VERSION_CONFLICT','관찰 기록이 다른 평가표에 연결되어 있습니다.',409)
                if payload==old['payload_json'] and data.expected_version in (old['version'],old['version']-1):
                    return view(old)
            current = old['version'] if old else 0
            if data.expected_version != current:
                raise DomainError('VERSION_CONFLICT','관찰 기록이 변경됐습니다. 최신 기록을 확인해 주세요.',409)
            stamp=now()
            values=dict(version=current+1, protocol=value.protocol, scenario=value.scenario, payload_json=payload,updated_at=stamp)
            if old:
                connection.execute(update(observations).where(observations.c.observation_id==identifier).values(**values))
            else:
                connection.execute(insert(observations).values(observation_id=identifier,assessment_id=aid,
                                   assessment_version=version,created_at=stamp,**values))
            return view(connection.execute(query).fetchone())

    @api.get('/field-observations/export.csv')
    def export(protocol:str=Query(min_length=1,max_length=100), scenario:Scenario|None=None):
        require_enabled()
        query=select(observations).where(observations.c.protocol==protocol)
        if scenario: query=query.where(observations.c.scenario==scenario)
        with db.session() as connection:
            rows=connection.execute(query.order_by(observations.c.created_at,observations.c.observation_id).limit(5001)).fetchall()
        if len(rows)>5000: raise DomainError('EXPORT_TOO_LARGE','작업 시나리오를 선택해 내보내기 범위를 줄여 주세요.',422)
        stream=io.StringIO(newline=''); writer=csv.writer(stream)
        metrics={'seconds':'작성 시간(초)','rework_requests':'보완 요청(회)','missed_risks':'중요 위험 누락(건)','unsuitable_measures':'부적절한 대책(건)'}
        writer.writerow(['관찰 ID','기록 버전','평가표 ID','평가표 버전','검증 계획','참여자 코드','작업','공통 조건',
                         '진행 순서','기존 결과물','검토자 코드','기존 방식 결과','SafeMate 결과',
                         *[label+' '+name for label in metrics.values() for name in ('기존','SafeMate','차이(SafeMate-기존)')],'관찰 메모'])
        for row in rows:
            record=view(row); v=record['observation']
            cells=[row['observation_id'],row['version'],row['assessment_id'],row['assessment_version'],v['protocol'],
                   v['participant'],SCENARIOS[v['scenario']],v['conditions'],ORDERS[v['order']],v['baseline_reference'],v['reviewer'],
                   OUTCOMES[v['manual']['outcome']],OUTCOMES[v['assisted']['outcome']]]
            for metric in metrics: cells.extend([v['manual'][metric],v['assisted'][metric],record['difference'][metric]])
            writer.writerow([safe_cell(cell) if isinstance(cell,str) else cell for cell in [*cells,v['notes']]])
        return Response(stream.getvalue().encode('utf-8-sig'),media_type='text/csv; charset=utf-8',
                        headers={'Content-Disposition':'attachment; filename="field-observations.csv"','Cache-Control':'no-store'})


if __name__ == '__main__':
    import argparse
    from .db import Database, database_url_from_env
    parser=argparse.ArgumentParser(description='현장 비교 관찰 기록 저장소 초기화')
    parser.add_argument('action',choices=['init'])
    parser.parse_args()
    database=Database(database_url_from_env())
    try:
        initialize(database)
        print('현장 관찰 기록 저장소 준비 완료')
    finally: database.close()
