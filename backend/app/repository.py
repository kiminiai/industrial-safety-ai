"""MySQL persistence with bounded reads, optimistic versions and idempotency.

Source cases are reference material, never actual workplace completion records.
"""
import hashlib
import json
import uuid
from collections import defaultdict
from sqlalchemy import select, insert, update, delete, func, and_
from .db import Database, now, insert_if_absent
from .errors import DomainError
from .models import AssessmentInput, AssessmentUpdate, SiteInput
from . import tables as t
from .measure_tracking import request_document, prepared_payload, attach_submitted, attach_snapshot

NOTICE = '작성 지원용 기록입니다. 저장은 안전성 확인·법적 적합·최종 승인을 뜻하지 않습니다.'

def new_id(prefix: str) -> str:
    return prefix + '_' + uuid.uuid4().hex

def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def asdict(row):
    return dict(row) if row is not None else None

def count(c, table, condition=None):
    query = select(func.count()).select_from(table)
    if condition is not None: query = query.where(condition)
    return c.execute(query).scalar()

class Repository:
    def __init__(self, db: Database): self.db = db

    def create_site(self, data: SiteInput, key: str | None = None) -> dict:
        scope = 'site:create'
        digest = hashlib.sha256(dump(data.model_dump()).encode()).hexdigest()
        with self.db.session(write=True) as c:
            if key is not None:
                # Reserve the request and insert its site in one transaction.
                # MySQL's unique key serializes concurrent retries across workers.
                insert_if_absent(c,t.idempotency_keys,{'scope':scope,'key':key,'request_hash':digest,
                    'response_json':None,'created_at':now()},['scope','key'])
                existing = c.execute(select(t.idempotency_keys).where(
                    t.idempotency_keys.c.scope == scope,t.idempotency_keys.c.key == key).with_for_update()).fetchone()
                if existing['request_hash'] != digest:
                    raise DomainError('IDEMPOTENCY_CONFLICT','동일 요청 키가 다른 현장 정보로 재사용되었습니다.',409)
                if existing['response_json'] is not None:
                    return json.loads(existing['response_json'])
            result = {'site_id': new_id('site'), **data.model_dump(), 'created_at': now()}
            c.execute(insert(t.sites).values(**result))
            if key is not None:
                c.execute(update(t.idempotency_keys).where(
                    t.idempotency_keys.c.scope == scope,t.idempotency_keys.c.key == key)
                    .values(response_json=dump(result)))
            return result

    def sites(self, limit=50, offset=0) -> dict:
        with self.db.session() as c:
            return {'total': count(c,t.sites), 'items': [dict(r) for r in c.execute(
                select(t.sites).order_by(t.sites.c.created_at.desc(),t.sites.c.site_id).limit(limit).offset(offset))]}

    def require_site(self, site_id):
        with self.db.session() as c:
            if c.execute(select(t.sites.c.site_id).where(t.sites.c.site_id == site_id)).fetchone() is None:
                raise DomainError('SITE_NOT_FOUND','등록된 현장 ID가 필요합니다.',422)

    def get_site(self, site_id):
        with self.db.session() as c:
            row = c.execute(select(t.sites).where(t.sites.c.site_id == site_id)).fetchone()
            if row is None:
                raise DomainError('SITE_NOT_FOUND', '현장을 찾지 못했습니다.', 404)
            return dict(row)

    def update_site(self, site_id, data):
        with self.db.session(write=True) as c:
            row = c.execute(select(t.sites).where(t.sites.c.site_id == site_id).with_for_update()).fetchone()
            if row is None:
                raise DomainError('SITE_NOT_FOUND', '현장을 찾지 못했습니다.', 404)
            current = dict(row)
            expected = (data.expected_name, data.expected_location)
            if (current['name'], current['location']) != expected:
                raise DomainError('SITE_CONFLICT', '현장 정보가 변경됐습니다. 입력을 보존하고 최신 정보를 확인하세요.', 409)
            c.execute(update(t.sites).where(t.sites.c.site_id == site_id).values(name=data.name, location=data.location))
            return {**current, 'name': data.name, 'location': data.location}

    def catalog(self, *, limit=20, offset=0, work_step=None, accident_type=None) -> dict:
        conditions = []
        if work_step is not None: conditions.append(t.hazard_catalog.c.work_step == work_step)
        if accident_type is not None: conditions.append(t.hazard_catalog.c.accident_type == accident_type)
        where = and_(*conditions) if conditions else None
        query = select(t.hazard_catalog)
        if where is not None: query = query.where(where)
        with self.db.session() as c:
            total = count(c,t.hazard_catalog,where)
            items = [dict(r) for r in c.execute(query.order_by(t.hazard_catalog.c.catalog_id).limit(limit).offset(offset))]
        return {'total':total,'items':items,'kind':'reference_cases',
                'notice':'과거 사례입니다. 현재 현장의 조치·위험등급·완료 상태가 아닙니다.'}

    def catalog_item(self, catalog_id):
        with self.db.session() as c:
            row=c.execute(select(t.hazard_catalog).where(t.hazard_catalog.c.catalog_id == catalog_id)).fetchone()
            if row is None: raise DomainError('NOT_FOUND','위험요인 참고 항목을 찾지 못했습니다.',404)
            return dict(row)

    @staticmethod
    def _chunk_query():
        return select(t.document_chunks.c.chunk_id,t.document_chunks.c.record_id,t.document_chunks.c.document_id,
            t.document_chunks.c.text,t.document_chunks.c.source_row,t.source_documents.c.source_name,
            t.source_documents.c.sheet_name,t.source_documents.c.sha256,t.source_documents.c.usage_scope,
            t.source_records.c.management_id).select_from(
                t.document_chunks.join(t.source_documents, t.document_chunks.c.document_id == t.source_documents.c.document_id)
                .join(t.source_records,t.document_chunks.c.record_id == t.source_records.c.record_id))

    def chunks(self, chunk_ids):
        ids=list(dict.fromkeys(chunk_ids))
        if not ids: return []
        if len(ids)>512: raise DomainError('TOO_MANY_SOURCES','한 번에 조회할 근거 수를 초과했습니다.',422)
        with self.db.session() as c:
            found={r['chunk_id']:dict(r) for r in c.execute(self._chunk_query().where(t.document_chunks.c.chunk_id.in_(ids)))}
        if any(x not in found for x in ids):
            raise DomainError('SOURCE_NOT_FOUND','참고자료를 찾지 못했습니다.',404)
        return [found[x] for x in ids]

    def chunk(self, chunk_id): return self.chunks([chunk_id])[0]

    def source_measure_items(self, chunk_ids):
        ids=list(dict.fromkeys(chunk_ids))
        if not ids:return {}
        if len(ids)>10:raise DomainError('TOO_MANY_SOURCES','초안 근거 수를 확인해 주세요.',422)
        with self.db.session() as c:
            return {r['chunk_id']:dict(r) for r in c.execute(select(
                t.hazard_catalog.c.chunk_id,t.hazard_catalog.c.catalog_id,t.hazard_catalog.c.work_step,
                t.hazard_catalog.c.hazard,t.hazard_catalog.c.current_measures,t.hazard_catalog.c.additional_measures)
                .where(t.hazard_catalog.c.chunk_id.in_(ids)))}

    def summary(self):
        with self.db.session() as c:
            return {n:count(c,t.metadata.tables[n]) for n in
                    ('source_documents','source_records','document_chunks','hazard_catalog','assessments')}

    @staticmethod
    def _read(c, assessment_id):
        row=c.execute(select(t.assessments,t.sites.c.name.label('site_name'),t.sites.c.location.label('site_location'),
            t.assessment_revisions.c.snapshot_json.label('_measure_snapshot'))
            .join(t.sites,t.assessments.c.site_id == t.sites.c.site_id)
            .outerjoin(t.assessment_revisions, and_(t.assessment_revisions.c.assessment_id == t.assessments.c.assessment_id,
                t.assessment_revisions.c.version == t.assessments.c.version))
            .where(t.assessments.c.assessment_id == assessment_id)).fetchone()
        if row is None: raise DomainError('NOT_FOUND','평가표를 찾지 못했습니다.',404)
        result=dict(row)
        snapshot=result.pop('_measure_snapshot')
        tasks=[dict(r) for r in c.execute(select(t.assessment_tasks)
            .where(t.assessment_tasks.c.assessment_id == assessment_id)
            .order_by(t.assessment_tasks.c.display_order,t.assessment_tasks.c.task_id))]
        risks=defaultdict(list); measures=defaultdict(list)
        # A constant four reads instead of one SQL query per task/risk item.
        risk_rows=[dict(r) for r in c.execute(select(t.risk_items).join(t.assessment_tasks,
            t.risk_items.c.task_id == t.assessment_tasks.c.task_id)
            .where(t.assessment_tasks.c.assessment_id == assessment_id)
            .order_by(t.risk_items.c.display_order,t.risk_items.c.risk_item_id))]
        measure_query=select(t.reduction_measures).join(t.risk_items,
            t.reduction_measures.c.risk_item_id == t.risk_items.c.risk_item_id).join(t.assessment_tasks,
            t.risk_items.c.task_id == t.assessment_tasks.c.task_id).where(
            t.assessment_tasks.c.assessment_id == assessment_id).order_by(t.reduction_measures.c.display_order)
        for r in c.execute(measure_query):
            measures[r['risk_item_id']].append({k:r[k] for k in ('measure_id','text','display_order')})
        for risk in risk_rows:
            risk['measures']=measures[risk['risk_item_id']]; risks[risk['task_id']].append(risk)
        for task in tasks: task['risk_items']=risks[task['task_id']]
        result['tasks']=tasks; result['notice']=NOTICE
        return attach_snapshot(result,json.loads(snapshot)) if snapshot else result

    @staticmethod
    def _references(c, payload, old):
        if c.execute(select(t.sites.c.site_id).where(t.sites.c.site_id == payload.site_id)).fetchone() is None:
            raise DomainError('SITE_NOT_FOUND','등록된 현장 ID가 필요합니다.',422)
        old_tasks={x['task_id'] for x in (old or {}).get('tasks',[])}
        old_risks={r['risk_item_id']:x['task_id'] for x in (old or {}).get('tasks',[]) for r in x['risk_items']}
        catalog_ids={r.catalog_id for task in payload.tasks for r in task.risk_items if r.catalog_id}
        run_ids={r.origin_run_id for task in payload.tasks for r in task.risk_items if r.origin_run_id}
        if catalog_ids:
            found={r[0] for r in c.execute(select(t.hazard_catalog.c.catalog_id).where(t.hazard_catalog.c.catalog_id.in_(catalog_ids)))}
            if found != catalog_ids: raise DomainError('CATALOG_NOT_FOUND','존재하지 않는 참고 위험요인 ID입니다.',422)
        if run_ids:
            found={r[0] for r in c.execute(select(t.ai_runs.c.run_id).where(t.ai_runs.c.run_id.in_(run_ids),t.ai_runs.c.status == 'succeeded'))}
            if found != run_ids: raise DomainError('INVALID_AI_RUN','검증을 통과한 AI 초안 실행 ID만 연결할 수 있습니다.',422)
        for task in payload.tasks:
            if task.task_id is not None and task.task_id not in old_tasks:
                raise DomainError('INVALID_TASK_ID','다른 평가표의 작업 ID 또는 새로 만든 임의 ID는 사용할 수 없습니다.',422)
            for risk in task.risk_items:
                if risk.risk_item_id is not None and old_risks.get(risk.risk_item_id) != task.task_id:
                    raise DomainError('INVALID_RISK_ID','위험 항목 ID와 기존 작업의 연결이 일치하지 않습니다.',422)
        if payload.document_state == 'saved' and (not payload.tasks or any(not x.risk_items for x in payload.tasks)):
            raise DomainError('INCOMPLETE_DOCUMENT','저장본에는 작업별 위험 항목이 필요합니다. 작성 중에는 draft를 사용하세요.',422)

    @staticmethod
    def _replace_children(c, assessment_id, payload, version, old=None):
        old_tasks={x['task_id'] for x in (old or {}).get('tasks',[])}
        old_risks={r['risk_item_id'] for x in (old or {}).get('tasks',[]) for r in x['risk_items']}
        incoming_tasks={x.task_id for x in payload.tasks if x.task_id}
        incoming_risks={r.risk_item_id for x in payload.tasks for r in x.risk_items if r.risk_item_id}
        removed=old_risks-incoming_risks
        if removed and c.execute(select(t.risk_photos.c.photo_id).where(t.risk_photos.c.risk_item_id.in_(removed)).limit(1)).fetchone():
            raise DomainError('ATTACHMENTS_PRESENT','첨부파일이 연결된 항목은 삭제 정책 합의 후 처리해야 합니다.',409)
        if old_risks: c.execute(delete(t.reduction_measures).where(t.reduction_measures.c.risk_item_id.in_(old_risks)))
        if removed: c.execute(delete(t.risk_items).where(t.risk_items.c.risk_item_id.in_(removed)))
        if old_tasks-incoming_tasks: c.execute(delete(t.assessment_tasks).where(t.assessment_tasks.c.task_id.in_(old_tasks-incoming_tasks)))
        measure_rows=[]
        for ti,task in enumerate(payload.tasks):
            tid=task.task_id or new_id('task')
            values={'assessment_id':assessment_id,'name':task.name,'description':task.description,
                    'conditions':task.conditions,'display_order':ti}
            if tid in old_tasks: c.execute(update(t.assessment_tasks).where(t.assessment_tasks.c.task_id == tid).values(**values))
            else: c.execute(insert(t.assessment_tasks).values(task_id=tid,**values))
            for ri,risk in enumerate(task.risk_items):
                rid=risk.risk_item_id or new_id('risk')
                values=risk.model_dump(mode='json',exclude={'risk_item_id','measures','current_measure_items'})
                values.update(task_id=tid,version=version,display_order=ri)
                if rid in old_risks: c.execute(update(t.risk_items).where(t.risk_items.c.risk_item_id == rid).values(**values))
                else: c.execute(insert(t.risk_items).values(risk_item_id=rid,**values))
                measure_rows.extend({'measure_id':new_id('measure'),'risk_item_id':rid,'text':m.text,'display_order':mi}
                                    for mi,m in enumerate(risk.measures))
        if measure_rows: c.executemany(insert(t.reduction_measures),measure_rows)

    def save(self, payload: AssessmentInput, key: str, assessment_id=None):
        scope='create' if assessment_id is None else 'update:'+assessment_id
        digest=hashlib.sha256(dump(request_document(payload)).encode()).hexdigest()
        with self.db.session(write=True) as c:
            # Reserve (scope,key) in the same transaction as the assessment write.
            # A concurrent replay waits on MySQL's UNIQUE key rather than duplicating.
            insert_if_absent(c,t.idempotency_keys,{'scope':scope,'key':key,'request_hash':digest,
                            'response_json':None,'created_at':now()},['scope','key'])
            existing=c.execute(select(t.idempotency_keys).where(t.idempotency_keys.c.scope == scope,
                t.idempotency_keys.c.key == key).with_for_update()).fetchone()
            if existing['request_hash'] != digest:
                raise DomainError('IDEMPOTENCY_CONFLICT','동일 요청 키가 다른 내용으로 재사용되었습니다.',409)
            if existing['response_json'] is not None: return json.loads(existing['response_json'])
            old=None
            if assessment_id is not None:
                locked=c.execute(select(t.assessments.c.version).where(
                    t.assessments.c.assessment_id == assessment_id).with_for_update()).fetchone()
                if locked is None: raise DomainError('NOT_FOUND','평가표를 찾지 못했습니다.',404)
                if not isinstance(payload,AssessmentUpdate) or locked['version'] != payload.expected_version:
                    raise DomainError('VERSION_CONFLICT','다른 수정이 먼저 저장됐습니다. 최신 평가표를 확인하세요.',409)
                old=self._read(c,assessment_id)
            self._references(c,payload,old)
            payload=prepared_payload(payload,old)
            version=old['version']+1 if old else 1
            stamp=now()
            values={k:v for k,v in payload.model_dump(mode='json').items() if k not in ('tasks','expected_version')}
            values.update(version=version,updated_at=stamp)
            if old:
                changed=c.execute(update(t.assessments).where(t.assessments.c.assessment_id == assessment_id,
                    t.assessments.c.version == payload.expected_version).values(**values))
                if changed.rowcount != 1: raise DomainError('VERSION_CONFLICT','평가표 버전이 변경됐습니다.',409)
            else:
                assessment_id=new_id('assessment')
                c.execute(insert(t.assessments).values(assessment_id=assessment_id,created_at=stamp,**values))
            self._replace_children(c,assessment_id,payload,version,old)
            result=attach_submitted(self._read(c,assessment_id),payload)
            c.execute(insert(t.assessment_revisions).values(assessment_id=assessment_id,version=version,
                snapshot_json=dump(result),created_at=stamp))
            c.execute(update(t.idempotency_keys).where(t.idempotency_keys.c.scope == scope,t.idempotency_keys.c.key == key)
                      .values(response_json=dump(result)))
            return result

    def get(self,assessment_id):
        with self.db.session() as c: return self._read(c,assessment_id)
    def assessments(self,limit=20,offset=0,site_id=None):
        where=t.assessments.c.site_id == site_id if site_id is not None else None
        query=select(t.assessments)
        if where is not None: query=query.where(where)
        with self.db.session() as c:
            return {'total':count(c,t.assessments,where),'items':[dict(r) for r in c.execute(
                query.order_by(t.assessments.c.updated_at.desc(),t.assessments.c.assessment_id).limit(limit).offset(offset))]}
    def revisions(self,assessment_id):
        with self.db.session() as c:
            if not c.execute(select(t.assessments.c.assessment_id).where(t.assessments.c.assessment_id == assessment_id)).fetchone():
                raise DomainError('NOT_FOUND','평가표를 찾지 못했습니다.',404)
            return [dict(r) for r in c.execute(select(t.assessment_revisions.c.version,t.assessment_revisions.c.created_at)
                .where(t.assessment_revisions.c.assessment_id == assessment_id).order_by(t.assessment_revisions.c.version))]
    def revision(self,assessment_id,version):
        with self.db.session() as c:
            r=c.execute(select(t.assessment_revisions.c.snapshot_json).where(t.assessment_revisions.c.assessment_id == assessment_id,
                t.assessment_revisions.c.version == version)).fetchone()
            if not r: raise DomainError('NOT_FOUND','평가표 버전을 찾지 못했습니다.',404)
            return json.loads(r[0])

    def draft_run(self,run_id):
        with self.db.session() as c:
            row=c.execute(select(t.ai_runs).where(t.ai_runs.c.run_id == run_id)).fetchone()
            if row is None: raise DomainError('NOT_FOUND','초안 실행기록을 찾지 못했습니다.',404)
            ids=[r[0] for r in c.execute(select(t.retrieval_evidence.c.chunk_id)
                .where(t.retrieval_evidence.c.run_id == run_id).order_by(t.retrieval_evidence.c.rank))]
        return {'run_id':row['run_id'],'status':row['status'],'work_text':row['work_text'],'model_name':row['model_name'],
                'prompt_version':row['prompt_version'],'error_code':row['error_code'],'elapsed_ms':row['elapsed_ms'],
                'data':json.loads(row['output_json']) if row['output_json'] else None,
                'evidence':self.chunks(ids),'created_at':row['created_at'],'notice':NOTICE}
