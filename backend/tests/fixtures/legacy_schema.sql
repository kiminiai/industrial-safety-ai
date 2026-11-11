PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
INSERT OR IGNORE INTO schema_versions VALUES(1, strftime('%Y-%m-%dT%H:%M:%fZ','now'));
CREATE TABLE IF NOT EXISTS source_documents(
 document_id TEXT PRIMARY KEY, source_name TEXT NOT NULL, sheet_name TEXT NOT NULL,
 sha256 TEXT NOT NULL UNIQUE, imported_at TEXT NOT NULL, record_count INTEGER NOT NULL,
 usage_scope TEXT NOT NULL DEFAULT 'local_only_pending_enterprise_approval'
);
CREATE TABLE IF NOT EXISTS source_records(
 record_id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES source_documents(document_id),
 source_row INTEGER NOT NULL CHECK(source_row>=2), management_id TEXT NOT NULL,
 raw_json TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 UNIQUE(document_id, source_row), UNIQUE(document_id, management_id)
);
CREATE TABLE IF NOT EXISTS document_chunks(
 chunk_id TEXT PRIMARY KEY, record_id TEXT NOT NULL UNIQUE REFERENCES source_records(record_id),
 document_id TEXT NOT NULL REFERENCES source_documents(document_id),
 text TEXT NOT NULL, source_row INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS hazard_catalog(
 catalog_id TEXT PRIMARY KEY, record_id TEXT UNIQUE REFERENCES source_records(record_id),
 chunk_id TEXT UNIQUE REFERENCES document_chunks(chunk_id), work_step TEXT NOT NULL,
 hazard TEXT NOT NULL, accident_type TEXT,
 current_measures TEXT, additional_measures TEXT, original_risk_grade TEXT, original_risk_calculation TEXT
);
CREATE TABLE IF NOT EXISTS sites(
 site_id TEXT PRIMARY KEY, name TEXT NOT NULL, location TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessments(
 assessment_id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES sites(site_id), title TEXT NOT NULL,
 assessment_date TEXT, author_name TEXT,
 document_state TEXT NOT NULL DEFAULT 'draft' CHECK(document_state IN ('draft','saved')),
 version INTEGER NOT NULL CHECK(version>=1), created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessment_tasks(
 task_id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL REFERENCES assessments(assessment_id),
 name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', conditions TEXT NOT NULL DEFAULT '',
 display_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_runs(
 run_id TEXT PRIMARY KEY, work_text TEXT NOT NULL, model_name TEXT NOT NULL,
 prompt_version TEXT NOT NULL, status TEXT NOT NULL,
 output_json TEXT, error_code TEXT, created_at TEXT NOT NULL, elapsed_ms REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS retrieval_evidence(
 run_id TEXT NOT NULL REFERENCES ai_runs(run_id), chunk_id TEXT NOT NULL REFERENCES document_chunks(chunk_id),
 rank INTEGER NOT NULL, used_in_output INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(run_id,chunk_id)
);
CREATE TABLE IF NOT EXISTS risk_items(
 risk_item_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES assessment_tasks(task_id),
 catalog_id TEXT REFERENCES hazard_catalog(catalog_id), origin_run_id TEXT REFERENCES ai_runs(run_id),
 hazard TEXT NOT NULL, current_measures TEXT, current_risk_level TEXT,
 expected_risk_level TEXT, assignee_name TEXT, assignee_department TEXT,
 due_date TEXT, completed_date TEXT, version INTEGER NOT NULL, display_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reduction_measures(
 measure_id TEXT PRIMARY KEY, risk_item_id TEXT NOT NULL REFERENCES risk_items(risk_item_id),
 text TEXT NOT NULL, display_order INTEGER NOT NULL
);
-- Existing ERD table retained; photo endpoints are deliberately not enabled in text MVP.
CREATE TABLE IF NOT EXISTS risk_photos(
 photo_id TEXT PRIMARY KEY, risk_item_id TEXT NOT NULL REFERENCES risk_items(risk_item_id),
 kind TEXT NOT NULL CHECK(kind IN ('before','after')), private_path TEXT NOT NULL,
 file_name TEXT NOT NULL, content_type TEXT NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes>0)
);
CREATE TABLE IF NOT EXISTS assessment_revisions(
 assessment_id TEXT NOT NULL REFERENCES assessments(assessment_id), version INTEGER NOT NULL,
 snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(assessment_id,version)
);
CREATE TABLE IF NOT EXISTS idempotency_keys(
 scope TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL,
 response_json TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(scope,key)
);
CREATE INDEX IF NOT EXISTS idx_catalog_work ON hazard_catalog(work_step);
CREATE INDEX IF NOT EXISTS idx_tasks_assessment ON assessment_tasks(assessment_id);
CREATE INDEX IF NOT EXISTS idx_items_task ON risk_items(task_id);
CREATE INDEX IF NOT EXISTS idx_assessments_site ON assessments(site_id,updated_at);
