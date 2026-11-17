# Assessment request workflow v1

Backend contract for WBS 78; frontend and analyst source are unchanged.

## Meaning and roles

Saved assessment revisions remain immutable and are not automatically submitted
or approved. A separate request links one assessment ID and an exact submitted
revision. Approval records a human document review, not legal certification or
proof that a safety measure was carried out. No automatic notifications are sent.

Administrators create requests, change assignee/deadline before submission,
request corrections, approve, cancel, or reopen an approved request with a reason.
Only the assigned active user submits. An administrator assigned as author cannot
approve their own request. Workers can list/read only currently assigned requests;
administrators can read all requests. This is the existing global admin/worker
policy, not tenant isolation or per-site membership enforcement.

## API (prefix /api/v1)

* `POST /assessment-requests`: site_id, title, assignee_user_id, due_at (Unix
  seconds), instructions, measurement_group (default `unclassified`).
* `GET /assessment-requests`: state, limit 1..100, offset 0..100000.
* `GET /assessment-requests/{id}` and `/request-form.txt`.
* `POST /assessment-requests/{id}/transitions`: expected_version, operation,
  optional note; submit requires assessment_id and assessment_version; amend
  requires due_at and/or assignee_user_id and a reason.
* `GET /assessment-requests/{id}/history`: after_version, limit 1..100;
  each immutable event includes actor, server timestamp, operation and snapshot.
* `GET /admin/workflow/assessment-metrics`: as_of (no future cutoff),
  measurement_group; at most 2,000 requests, otherwise 422.

Every mutation requires an `Idempotency-Key` of 8..100 ASCII letters, digits or
`_.:-`. Repeating identical content returns the original response; conflicting
reuse or a stale expected_version returns 409. A request may retain one assessment
identity across resubmissions; an assessment cannot link to two requests.

State transitions: requested -> submitted -> approved or changes_requested;
changes_requested -> submitted; nonterminal -> cancelled; approved ->
changes_requested via reopen. Reasons are required for corrections, cancellation,
reopening and request amendments. History preserves prior approvals and deadlines.

## Measurement limits

KPI 6 uses recorded correction counts across submitted requests. KPI 7 uses the
first submission through latest approval in calendar seconds. Reopened requests
are pending until reapproved. Historical cutoffs reconstruct events as of that
time instead of reading current state. Cohorts are isolated; automated checks use
`verification`. A field label does not verify real-world participation. KPI 8 now
accepts explicit reviewer observations linked to every completed decision round;
it remains unmeasured when any required observation is absent or incomplete.
See [review observation contract](REVIEW_ACTIVITY_20261117.md). These APIs do not claim
quality improvements, accident reduction, or a complete end-to-end user funnel.

## Storage and rollout

Two additive tables in the separate account database: service_work_items and
service_work_events. Current entities, immutable revisions, per-actor delivery
keys and unique assessment links are stored transactionally. Original business
assessment tables do not change. Existing account backups restore with empty new
tables; SQL NULL semantics are retained in unique/FK validation.

Before rollout run `scripts.initialize_kpi_schema --backup <new-private-path>`
using AUTH_DATABASE_URL loaded privately. It checks existing schema, saves and
validates a private backup, then adds missing tables. Never publish the backup.
Restart only the verified backend process; preserve gateway, frontend and model
services. Confirm HTTPS release commit, roles, idempotency, source preservation,
history, metrics and backup on actual MySQL before marking operational completion.
