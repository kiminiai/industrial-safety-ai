# 실행 DB 구조 대조

구조 검사 통과 후 생성한 명세입니다. 업무 행·개인정보·비밀번호를 읽거나 출력하지 않습니다.

계약: `safemate-schema-contract-v1` · 전체 구조 지문: `e04ecb3fccd9c7a86fc706bf3355ce734468faa8e42806a823836873ecb6d99f`

코어 버전: 2 · TBM 확장: 1 · 계정 DB: 별도 숫자 버전 표가 없어 구조 지문으로 구분.

JSON 내부 참조와 DB 간 참조는 응용 계층에서 검사합니다. 아래 관계도는 물리 FK만 표시합니다.

## business DB

테이블 22개 · 관측 구조 지문 `3b8e18e0524b7b6f2b068cebcfa259d689c2bc5bf7815c0beac9d199b67709b0`

```mermaid
flowchart LR
  ai_runs["ai_runs"]
  assessment_revisions["assessment_revisions"]
  assessment_tasks["assessment_tasks"]
  assessments["assessments"]
  document_chunks["document_chunks"]
  draft_requests["draft_requests"]
  field_observations["field_observations"]
  hazard_catalog["hazard_catalog"]
  idempotency_keys["idempotency_keys"]
  operation_locks["operation_locks"]
  reduction_measures["reduction_measures"]
  retrieval_evidence["retrieval_evidence"]
  risk_items["risk_items"]
  risk_photos["risk_photos"]
  schema_versions["schema_versions"]
  sites["sites"]
  source_documents["source_documents"]
  source_records["source_records"]
  tbm_extension_versions["tbm_extension_versions"]
  tbm_preparation_requests["tbm_preparation_requests"]
  tbm_preparation_revisions["tbm_preparation_revisions"]
  tbm_preparations["tbm_preparations"]
  assessment_revisions -->|assessment_id| assessments
  assessment_tasks -->|assessment_id| assessments
  assessments -->|site_id| sites
  document_chunks -->|document_id| source_documents
  document_chunks -->|record_id| source_records
  draft_requests -->|run_id| ai_runs
  field_observations -->|assessment_id, assessment_version| assessment_revisions
  hazard_catalog -->|chunk_id| document_chunks
  hazard_catalog -->|record_id| source_records
  reduction_measures -->|risk_item_id| risk_items
  retrieval_evidence -->|chunk_id| document_chunks
  retrieval_evidence -->|run_id| ai_runs
  risk_items -->|catalog_id| hazard_catalog
  risk_items -->|origin_run_id| ai_runs
  risk_items -->|task_id| assessment_tasks
  risk_photos -->|risk_item_id| risk_items
  source_records -->|document_id| source_documents
  tbm_preparation_requests -->|tbm_id, version| tbm_preparation_revisions
  tbm_preparation_revisions -->|tbm_id| tbm_preparations
  tbm_preparations -->|site_id| sites
```

### ai_runs

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|run_id|VARCHAR(120)|불가|PK|
|work_text|LONGTEXT|불가||
|model_name|VARCHAR(200)|불가||
|prompt_version|VARCHAR(100)|불가||
|status|VARCHAR(30)|불가||
|output_json|LONGTEXT|허용||
|error_code|VARCHAR(80)|허용||
|created_at|VARCHAR(40)|불가||
|elapsed_ms|DOUBLE|불가||

INDEX: `idx_runs_created(created_at)`

### assessment_revisions

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|assessment_id|VARCHAR(120)|불가|PK, FK|
|version|INTEGER|불가|PK|
|snapshot_json|LONGTEXT|불가||
|created_at|VARCHAR(40)|불가||

FK: `(assessment_id)` → `assessments(assessment_id)`

### assessment_tasks

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|task_id|VARCHAR(120)|불가|PK|
|assessment_id|VARCHAR(120)|불가|FK|
|name|VARCHAR(300)|불가||
|description|LONGTEXT|불가||
|conditions|LONGTEXT|불가||
|display_order|INTEGER|불가||

FK: `(assessment_id)` → `assessments(assessment_id)`

INDEX: `idx_tasks_assessment(assessment_id)`

### assessments

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|assessment_id|VARCHAR(120)|불가|PK|
|site_id|VARCHAR(120)|불가|FK|
|title|VARCHAR(300)|불가||
|assessment_date|VARCHAR(10)|허용||
|author_name|VARCHAR(100)|허용||
|document_state|VARCHAR(10)|불가||
|version|INTEGER|불가||
|created_at|VARCHAR(40)|불가||
|updated_at|VARCHAR(40)|불가||

FK: `(site_id)` → `sites(site_id)`

INDEX: `idx_assessments_site(site_id, updated_at)`

### document_chunks

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|chunk_id|VARCHAR(120)|불가|PK|
|record_id|VARCHAR(120)|불가|FK|
|document_id|VARCHAR(120)|불가|FK|
|text|LONGTEXT|불가||
|source_row|INTEGER|불가||

FK: `(document_id)` → `source_documents(document_id)`

FK: `(record_id)` → `source_records(record_id)`

UNIQUE: `(record_id)`

### draft_requests

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|request_key|VARCHAR(100)|불가|PK|
|request_hash|VARCHAR(64)|불가||
|run_id|VARCHAR(120)|불가|FK|

FK: `(run_id)` → `ai_runs(run_id)`

### field_observations

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|observation_id|VARCHAR(36)|불가|PK|
|assessment_id|VARCHAR(120)|불가|FK|
|assessment_version|INTEGER|불가|FK|
|version|INTEGER|불가||
|protocol|VARCHAR(100)|불가||
|scenario|VARCHAR(30)|불가||
|payload_json|LONGTEXT|불가||
|created_at|VARCHAR(40)|불가||
|updated_at|VARCHAR(40)|불가||

FK: `(assessment_id, assessment_version)` → `assessment_revisions(assessment_id, version)`

INDEX: `idx_observation_protocol(protocol, scenario)`; `idx_observation_revision(assessment_id, assessment_version)`

### hazard_catalog

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|catalog_id|VARCHAR(120)|불가|PK|
|record_id|VARCHAR(120)|허용|FK|
|chunk_id|VARCHAR(120)|허용|FK|
|work_step|VARCHAR(300)|불가||
|hazard|LONGTEXT|불가||
|accident_type|VARCHAR(200)|허용||
|current_measures|LONGTEXT|허용||
|additional_measures|LONGTEXT|허용||
|original_risk_grade|VARCHAR(80)|허용||
|original_risk_calculation|LONGTEXT|허용||

FK: `(chunk_id)` → `document_chunks(chunk_id)`

FK: `(record_id)` → `source_records(record_id)`

UNIQUE: `(chunk_id)`; `(record_id)`

INDEX: `idx_catalog_accident(accident_type)`; `idx_catalog_work(work_step)`

### idempotency_keys

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|scope|VARCHAR(160)|불가|PK|
|key|VARCHAR(100)|불가|PK|
|request_hash|VARCHAR(64)|불가||
|response_json|LONGTEXT|허용||
|created_at|VARCHAR(40)|불가||

### operation_locks

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|lock_key|VARCHAR(128)|불가|PK|

### reduction_measures

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|measure_id|VARCHAR(120)|불가|PK|
|risk_item_id|VARCHAR(120)|불가|FK|
|text|LONGTEXT|불가||
|display_order|INTEGER|불가||

FK: `(risk_item_id)` → `risk_items(risk_item_id)`

### retrieval_evidence

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|run_id|VARCHAR(120)|불가|PK, FK|
|chunk_id|VARCHAR(120)|불가|PK, FK|
|rank|INTEGER|불가||
|used_in_output|INTEGER|불가||

FK: `(chunk_id)` → `document_chunks(chunk_id)`

FK: `(run_id)` → `ai_runs(run_id)`

### risk_items

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|risk_item_id|VARCHAR(120)|불가|PK|
|task_id|VARCHAR(120)|불가|FK|
|catalog_id|VARCHAR(120)|허용|FK|
|origin_run_id|VARCHAR(120)|허용|FK|
|hazard|LONGTEXT|불가||
|current_measures|LONGTEXT|허용||
|current_risk_level|VARCHAR(80)|허용||
|expected_risk_level|VARCHAR(80)|허용||
|assignee_name|VARCHAR(100)|허용||
|assignee_department|VARCHAR(150)|허용||
|due_date|VARCHAR(10)|허용||
|completed_date|VARCHAR(10)|허용||
|version|INTEGER|불가||
|display_order|INTEGER|불가||

FK: `(catalog_id)` → `hazard_catalog(catalog_id)`

FK: `(origin_run_id)` → `ai_runs(run_id)`

FK: `(task_id)` → `assessment_tasks(task_id)`

INDEX: `idx_items_task(task_id)`

### risk_photos

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|photo_id|VARCHAR(120)|불가|PK|
|risk_item_id|VARCHAR(120)|불가|FK|
|kind|VARCHAR(10)|불가||
|private_path|LONGTEXT|불가||
|file_name|VARCHAR(500)|불가||
|content_type|VARCHAR(200)|불가||
|size_bytes|INTEGER|불가||

FK: `(risk_item_id)` → `risk_items(risk_item_id)`

### schema_versions

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|version|INTEGER|불가|PK|
|applied_at|VARCHAR(40)|불가||

### sites

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|site_id|VARCHAR(120)|불가|PK|
|name|VARCHAR(300)|불가||
|location|VARCHAR(500)|허용||
|created_at|VARCHAR(40)|불가||

### source_documents

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|document_id|VARCHAR(120)|불가|PK|
|source_name|VARCHAR(500)|불가||
|sheet_name|VARCHAR(300)|불가||
|sha256|VARCHAR(64)|불가||
|imported_at|VARCHAR(40)|불가||
|record_count|INTEGER|불가||
|usage_scope|VARCHAR(80)|불가||

UNIQUE: `(sha256)`

### source_records

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|record_id|VARCHAR(120)|불가|PK|
|document_id|VARCHAR(120)|불가|FK|
|source_row|INTEGER|불가||
|management_id|VARCHAR(300)|불가||
|raw_json|LONGTEXT|불가||
|content_sha256|VARCHAR(64)|불가||

FK: `(document_id)` → `source_documents(document_id)`

UNIQUE: `(document_id, management_id)`; `(document_id, source_row)`

### tbm_extension_versions

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|version|INTEGER|불가|PK|
|applied_at|VARCHAR(40)|불가||

### tbm_preparation_requests

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|scope|VARCHAR(160)|불가|PK|
|request_key|VARCHAR(100)|불가|PK|
|request_sha256|VARCHAR(64)|불가||
|tbm_id|VARCHAR(120)|불가|FK|
|version|INTEGER|불가|FK|
|created_at|VARCHAR(40)|불가||

FK: `(tbm_id, version)` → `tbm_preparation_revisions(tbm_id, version)`

### tbm_preparation_revisions

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|tbm_id|VARCHAR(120)|불가|PK, FK|
|version|INTEGER|불가|PK|
|snapshot_json|LONGTEXT|불가||
|snapshot_sha256|VARCHAR(64)|불가||
|created_at|VARCHAR(40)|불가||

FK: `(tbm_id)` → `tbm_preparations(tbm_id)`

### tbm_preparations

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|tbm_id|VARCHAR(120)|불가|PK|
|site_id|VARCHAR(120)|불가|FK|
|title|VARCHAR(300)|불가||
|work_date|VARCHAR(10)|불가||
|version|INTEGER|불가||
|created_at|VARCHAR(40)|불가||
|updated_at|VARCHAR(40)|불가||
|snapshot_json|LONGTEXT|불가||
|snapshot_sha256|VARCHAR(64)|불가||

FK: `(site_id)` → `sites(site_id)`

INDEX: `idx_tbm_site_date(site_id, work_date, tbm_id)`; `idx_tbm_updated(updated_at, tbm_id)`

## access DB

테이블 13개 · 관측 구조 지문 `3405451906c36266f26f865fc4c0dc8e9a14cad2d4f7c356367f3c5b404485e5`

```mermaid
flowchart LR
  service_attempt_links["service_attempt_links"]
  service_event_context["service_event_context"]
  service_kpi_packets["service_kpi_packets"]
  service_login_attempts["service_login_attempts"]
  service_notification_requests["service_notification_requests"]
  service_notifications["service_notifications"]
  service_page_visits["service_page_visits"]
  service_sessions["service_sessions"]
  service_step_events["service_step_events"]
  service_tbm_input_drafts["service_tbm_input_drafts"]
  service_users["service_users"]
  service_work_events["service_work_events"]
  service_work_items["service_work_items"]
  service_attempt_links -->|user_id| service_users
  service_event_context -->|user_id, event_id| service_step_events
  service_kpi_packets -->|user_id| service_users
  service_notification_requests -->|sender_id| service_users
  service_notifications -->|recipient_id| service_users
  service_notifications -->|sender_id| service_users
  service_page_visits -->|user_id| service_users
  service_sessions -->|user_id| service_users
  service_step_events -->|user_id| service_users
  service_tbm_input_drafts -->|user_id| service_users
  service_work_events -->|kind, work_id| service_work_items
  service_work_events -->|user_id| service_users
  service_work_items -->|assignee_user_id| service_users
  service_work_items -->|created_by| service_users
```

### service_attempt_links

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK, FK|
|attempt_id|VARCHAR(64)|불가|PK|
|assessment_id|VARCHAR(120)|불가|PK|
|assessment_version|INTEGER|불가|PK|
|created_at|INTEGER|불가||

FK: `(user_id)` → `service_users(user_id)`

### service_event_context

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK, FK|
|event_id|VARCHAR(64)|불가|PK, FK|
|page_id|VARCHAR(64)|허용||
|target|VARCHAR(64)|허용||

FK: `(user_id, event_id)` → `service_step_events(user_id, event_id)`

### service_kpi_packets

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|packet_id|VARCHAR(100)|불가|PK|
|user_id|VARCHAR(64)|불가|FK|
|payload_hash|VARCHAR(64)|불가||
|payload_json|LONGTEXT|불가||
|created_at|INTEGER|불가||

FK: `(user_id)` → `service_users(user_id)`

### service_login_attempts

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|account_hash|VARCHAR(64)|불가|PK|
|window_start|INTEGER|불가||
|failures|INTEGER|불가||

### service_notification_requests

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|sender_id|VARCHAR(64)|불가|PK, FK|
|request_key|VARCHAR(100)|불가|PK|
|request_hash|VARCHAR(64)|불가||
|response_json|TEXT|불가||

FK: `(sender_id)` → `service_users(user_id)`

### service_notifications

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|sequence|INTEGER|불가|PK|
|notification_id|VARCHAR(64)|불가||
|recipient_id|VARCHAR(64)|불가|FK|
|sender_id|VARCHAR(64)|불가|FK|
|assessment_id|VARCHAR(120)|불가||
|assessment_version|INTEGER|불가||
|message|VARCHAR(500)|불가||
|created_at|INTEGER|불가||
|read_at|INTEGER|허용||

FK: `(recipient_id)` → `service_users(user_id)`

FK: `(sender_id)` → `service_users(user_id)`

UNIQUE: `(notification_id)`

### service_page_visits

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK, FK|
|visit_id|VARCHAR(64)|불가|PK|
|page_id|VARCHAR(80)|불가||
|step_id|VARCHAR(80)|불가||
|revision|INTEGER|불가||
|elapsed_ms|INTEGER|불가||
|active_ms|INTEGER|불가||
|outcome|VARCHAR(20)|불가||
|received_at|INTEGER|불가||
|updated_at|INTEGER|불가||
|payload_hash|VARCHAR(64)|불가||

FK: `(user_id)` → `service_users(user_id)`

INDEX: `ix_service_page_visits_received(received_at)`

### service_sessions

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|token_hash|VARCHAR(64)|불가|PK|
|user_id|VARCHAR(64)|불가|FK|
|expires_at|INTEGER|불가||
|revoked|INTEGER|불가||

FK: `(user_id)` → `service_users(user_id)`

### service_step_events

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|sequence|INTEGER|불가|PK|
|user_id|VARCHAR(64)|불가|FK|
|event_id|VARCHAR(64)|불가||
|session_id|VARCHAR(64)|불가||
|attempt_id|VARCHAR(64)|불가||
|flow_id|VARCHAR(20)|불가||
|flow_version|VARCHAR(64)|불가||
|ui_version|VARCHAR(64)|불가||
|step_id|VARCHAR(80)|불가||
|step_visit_id|VARCHAR(64)|불가||
|event_index|INTEGER|불가||
|event_type|VARCHAR(20)|불가||
|occurred_at|INTEGER|불가||
|elapsed_ms|INTEGER|불가||
|active_ms|INTEGER|불가||
|outcome|VARCHAR(20)|불가||
|wait_ms|INTEGER|불가||
|request_id|VARCHAR(64)|허용||
|error_code|VARCHAR(64)|허용||
|received_at|INTEGER|불가||
|payload_hash|VARCHAR(64)|불가||

FK: `(user_id)` → `service_users(user_id)`

UNIQUE: `(user_id, attempt_id, event_index)`; `(user_id, event_id)`

INDEX: `ix_step_events_attempt(user_id, attempt_id)`; `ix_step_events_received(received_at, sequence)`

### service_tbm_input_drafts

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK, FK|
|draft_id|VARCHAR(64)|불가|PK|
|version|INTEGER|불가||
|input_json|TEXT|불가||
|created_at|INTEGER|불가||
|updated_at|INTEGER|불가||

FK: `(user_id)` → `service_users(user_id)`

### service_users

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK|
|username|VARCHAR(100)|불가||
|display_name|VARCHAR(100)|불가||
|password_hash|VARCHAR(200)|불가||
|role|VARCHAR(10)|불가||
|active|INTEGER|불가||

UNIQUE: `(username)`

### service_work_events

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|user_id|VARCHAR(64)|불가|PK, FK|
|request_key|VARCHAR(100)|불가|PK|
|request_hash|VARCHAR(64)|불가||
|kind|VARCHAR(20)|불가|FK|
|work_id|VARCHAR(64)|불가|FK|
|version|INTEGER|불가||
|operation|VARCHAR(40)|불가||
|received_at|INTEGER|불가||
|response_json|LONGTEXT|불가||

FK: `(kind, work_id)` → `service_work_items(kind, work_id)`

FK: `(user_id)` → `service_users(user_id)`

UNIQUE: `(kind, work_id, version)`

### service_work_items

|필드|SQL 자료형|NULL|키|
|---|---|---|---|
|kind|VARCHAR(20)|불가|PK|
|work_id|VARCHAR(64)|불가|PK|
|version|INTEGER|불가||
|payload_json|LONGTEXT|불가||
|assignee_user_id|VARCHAR(64)|허용|FK|
|state|VARCHAR(40)|불가||
|request_assessment_id|VARCHAR(120)|허용||
|created_by|VARCHAR(64)|불가|FK|
|updated_at|INTEGER|불가||

FK: `(assignee_user_id)` → `service_users(user_id)`

FK: `(created_by)` → `service_users(user_id)`

UNIQUE: `(kind, request_assessment_id)`

INDEX: `ix_work_assignment(kind, assignee_user_id, updated_at)`

## 응용 계층 참조

|저장 위치|참조 대상|키|
|---|---|---|
|access.service_work_items.payload_json|business.assessment_revisions|assessment_id + assessment_version|
|access.service_attempt_links|business.assessment_revisions|assessment_id + assessment_version|
|access.service_notifications|business.assessment_revisions|assessment_id + assessment_version|
|business.tbm_preparation_revisions.snapshot_json|business.assessment_revisions|input.assessment_reference.assessment_id + version|
|access.service_work_items.payload_json (tbm_delivery)|business.tbm_preparation_revisions|tbm_id + tbm_version|

## 검사 범위 밖

다음 항목을 검사하거나 보장하지 않습니다: CHECK expressions, DEFAULT clauses, foreign key delete/update actions, extra indexes/unique constraints, stored JSON payload schema, business row links, concurrent DDL changes during inspection.

이 도구는 스키마 초기화·변경·복구를 수행하지 않습니다. 팀 ERD 확정 및 이관 승인과 구분합니다.
