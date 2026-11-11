"""SQLAlchemy Core schema: MySQL 8.4/InnoDB, immutable source corpus.

SQLite is used ONLY by explicitly selected offline tests, never as an application
fallback. Large JSON strings are LONGTEXT, not TEXT(64KiB) or native JSON, so raw
source strings and immutable snapshots round-trip without JSON reformatting.
"""
from sqlalchemy import (MetaData, Table, Column, String, Text, Integer, Double,
                        ForeignKey, CheckConstraint, UniqueConstraint, Index)
from sqlalchemy.dialects.mysql import LONGTEXT

metadata = MetaData(naming_convention={
    'ix': 'ix_%(table_name)s_%(column_0_name)s',
    'uq': 'uq_%(table_name)s_%(column_0_N_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
})
OPTS = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4',
            mysql_collate='utf8mb4_0900_bin')
BIG = Text().with_variant(LONGTEXT(), 'mysql')

def table(name, *args):
    return Table(name, metadata, *args, **OPTS)

def ident(name, *args, primary_key=False, nullable=False):
    return Column(name, String(120), *args, primary_key=primary_key, nullable=nullable)

def stamp(name):
    return Column(name, String(40), nullable=False)  # UTC ISO8601; preserve v0.1 values

schema_versions = table('schema_versions', Column('version', Integer, primary_key=True, autoincrement=False), stamp('applied_at'))
operation_locks = table('operation_locks', Column('lock_key', String(128), primary_key=True))
source_documents = table('source_documents',
    ident('document_id', primary_key=True), Column('source_name', String(500), nullable=False),
    Column('sheet_name', String(300), nullable=False), Column('sha256', String(64), unique=True, nullable=False),
    stamp('imported_at'), Column('record_count', Integer, nullable=False),
    Column('usage_scope', String(80), nullable=False, server_default='local_only_pending_enterprise_approval'))
source_records = table('source_records',
    ident('record_id', primary_key=True), ident('document_id', ForeignKey('source_documents.document_id')),
    Column('source_row', Integer, nullable=False), Column('management_id', String(300), nullable=False),
    Column('raw_json', BIG, nullable=False), Column('content_sha256', String(64), nullable=False),
    UniqueConstraint('document_id', 'source_row'), UniqueConstraint('document_id', 'management_id'),
    CheckConstraint('source_row>=2', name='ck_source_row'))
document_chunks = table('document_chunks',
    ident('chunk_id', primary_key=True), ident('record_id', ForeignKey('source_records.record_id')),
    ident('document_id', ForeignKey('source_documents.document_id')),
    Column('text', BIG, nullable=False), Column('source_row', Integer, nullable=False), UniqueConstraint('record_id'))
hazard_catalog = table('hazard_catalog',
    ident('catalog_id', primary_key=True), ident('record_id', ForeignKey('source_records.record_id'), nullable=True),
    ident('chunk_id', ForeignKey('document_chunks.chunk_id'), nullable=True),
    Column('work_step', String(300), nullable=False), Column('hazard', BIG, nullable=False),
    Column('accident_type', String(200)), Column('current_measures', BIG), Column('additional_measures', BIG),
    Column('original_risk_grade', String(80)), Column('original_risk_calculation', BIG),
    UniqueConstraint('record_id'), UniqueConstraint('chunk_id'))
sites = table('sites', ident('site_id', primary_key=True), Column('name', String(300), nullable=False),
              Column('location', String(500)), stamp('created_at'))
assessments = table('assessments', ident('assessment_id', primary_key=True),
    ident('site_id', ForeignKey('sites.site_id')), Column('title', String(300), nullable=False),
    Column('assessment_date', String(10)), Column('author_name', String(100)),
    Column('document_state', String(10), nullable=False, server_default='draft'),
    Column('version', Integer, nullable=False), stamp('created_at'), stamp('updated_at'),
    CheckConstraint("document_state IN ('draft','saved')", name='ck_document_state'),
    CheckConstraint('version>=1', name='ck_assessment_version'))
assessment_tasks = table('assessment_tasks', ident('task_id', primary_key=True),
    ident('assessment_id', ForeignKey('assessments.assessment_id')), Column('name', String(300), nullable=False),
    Column('description', BIG, nullable=False), Column('conditions', BIG, nullable=False),
    Column('display_order', Integer, nullable=False))
ai_runs = table('ai_runs', ident('run_id', primary_key=True), Column('work_text', BIG, nullable=False),
    Column('model_name', String(200), nullable=False), Column('prompt_version', String(100), nullable=False),
    Column('status', String(30), nullable=False), Column('output_json', BIG), Column('error_code', String(80)),
    stamp('created_at'), Column('elapsed_ms', Double, nullable=False, server_default='0'))
retrieval_evidence = table('retrieval_evidence',
    ident('run_id', ForeignKey('ai_runs.run_id'), primary_key=True),
    ident('chunk_id', ForeignKey('document_chunks.chunk_id'), primary_key=True),
    Column('rank', Integer, nullable=False), Column('used_in_output', Integer, nullable=False, server_default='0'))
risk_items = table('risk_items', ident('risk_item_id', primary_key=True),
    ident('task_id', ForeignKey('assessment_tasks.task_id')),
    ident('catalog_id', ForeignKey('hazard_catalog.catalog_id'), nullable=True),
    ident('origin_run_id', ForeignKey('ai_runs.run_id'), nullable=True),
    Column('hazard', BIG, nullable=False), Column('current_measures', BIG),
    Column('current_risk_level', String(80)), Column('expected_risk_level', String(80)),
    Column('assignee_name', String(100)), Column('assignee_department', String(150)),
    Column('due_date', String(10)), Column('completed_date', String(10)),
    Column('version', Integer, nullable=False), Column('display_order', Integer, nullable=False))
reduction_measures = table('reduction_measures', ident('measure_id', primary_key=True),
    ident('risk_item_id', ForeignKey('risk_items.risk_item_id')), Column('text', BIG, nullable=False),
    Column('display_order', Integer, nullable=False))
# Kept from the supplied schema. No photo upload/analysis endpoint is enabled.
risk_photos = table('risk_photos', ident('photo_id', primary_key=True),
    ident('risk_item_id', ForeignKey('risk_items.risk_item_id')), Column('kind', String(10), nullable=False),
    Column('private_path', BIG, nullable=False), Column('file_name', String(500), nullable=False),
    Column('content_type', String(200), nullable=False), Column('size_bytes', Integer, nullable=False),
    CheckConstraint("kind IN ('before','after')", name='ck_photo_kind'),
    CheckConstraint('size_bytes>0', name='ck_photo_size'))
assessment_revisions = table('assessment_revisions',
    ident('assessment_id', ForeignKey('assessments.assessment_id'), primary_key=True),
    Column('version', Integer, primary_key=True), Column('snapshot_json', BIG, nullable=False), stamp('created_at'))
idempotency_keys = table('idempotency_keys', Column('scope', String(160), primary_key=True),
    Column('key', String(100), primary_key=True), Column('request_hash', String(64), nullable=False),
    Column('response_json', BIG, nullable=True), stamp('created_at'))
draft_requests = table('draft_requests', Column('request_key', String(100), primary_key=True),
    Column('request_hash', String(64), nullable=False), ident('run_id', ForeignKey('ai_runs.run_id')))
for name, cols in [
    ('idx_catalog_work', [hazard_catalog.c.work_step]),
    ('idx_catalog_accident', [hazard_catalog.c.accident_type]),
    ('idx_tasks_assessment', [assessment_tasks.c.assessment_id]),
    ('idx_items_task', [risk_items.c.task_id]),
    ('idx_assessments_site', [assessments.c.site_id, assessments.c.updated_at]),
    ('idx_runs_created', [ai_runs.c.created_at]),
]:
    Index(name, *cols)

# Original tables only: migrating a SQLite snapshot never invents operations/logs.
LEGACY_TABLE_NAMES = (
    'source_documents', 'source_records', 'document_chunks', 'hazard_catalog',
    'sites', 'assessments', 'assessment_tasks', 'ai_runs', 'retrieval_evidence',
    'risk_items', 'reduction_measures', 'risk_photos', 'assessment_revisions', 'idempotency_keys',
)
SCHEMA_VERSION = 2
