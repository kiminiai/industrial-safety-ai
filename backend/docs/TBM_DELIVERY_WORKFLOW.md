# TBM delivery reports v1

WBS 80 backend. Preparation/PPT generation never creates a delivery record.

`POST /api/v1/tbm-deliveries` requires approved_request_id, tbm_id/tbm_version,
started_at/ended_at (Unix seconds, end after start and no future completion),
participant_refs (1..100 distinct opaque references), education_content,
action_notes and evidence_refs (1..20 distinct opaque references). Reporter is
the authenticated administrator or assigned assessment-request author. The
approved request must currently be approved and the main TBM preparation's
assessment ID/version/site must match exactly. Unrelated or standalone TBM
prototype storage is not accepted. Cohort and approval/request version are frozen.

`GET /api/v1/tbm-deliveries` supports limit/offset. Administrators see all reports;
workers only their own reports. `GET /api/v1/tbm-deliveries/{id}` reads a report.
`POST /api/v1/tbm-deliveries/{id}/corrections` appends a new version using the
complete delivery content, expected_version and correction_reason. It cannot
change the linked preparation or approved source. `GET .../{id}/history` returns
immutable original/corrected snapshots, actor IDs and server received times,
paginated with after_version/limit.

All mutations require Idempotency-Key (8..100 ASCII letters/digits/`_.:-`). Same
key and content replays the original response; conflicting keys or stale versions
return 409. There is at most one delivery per preparation revision; use correction
history rather than creating duplicates. Prototype storage is limited to 2,000
reports. Workflow transactions reuse account tables; no new schema is required
after the assessment request rollout. Original preparation/assessment is unchanged.

Every record is a human assertion. Participant references are not identity,
presence or signatures. Evidence references are not verification of file contents.
No statutory training credit, education quality or actual safety effect is
certified. No automatic notifications, transcription or external upload occurs.
Use `verification` source requests for synthetic tests. Frontend attendance input,
real participants, evidence retention policy and field validation remain separate.
