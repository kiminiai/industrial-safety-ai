# Corrective action workflow v1

WBS 191 backend support; no frontend or analysis source modifications.

All paths use `/api/v1`. Login is required; administrators create actions from a
currently human-approved assessment request. The request's exact assessment
revision, approved request version and measurement cohort are frozen in the action.
The assigned active user reports performance with a note and 1..20 unique opaque
evidence references. References do not upload files or verify their contents.
Only a different administrator can confirm or return that report with a reason.
Confirmation records that administrator's assertion, not independent proof of
actual safety. No notifications or external messages are sent.

* `POST /corrective-actions`: approved_request_id, title, instructions,
  assignee_user_id, due_at (Unix seconds).
* `GET /corrective-actions`: limit/offset; workers only see assigned actions.
* `GET /corrective-actions/{id}`.
* `POST /corrective-actions/{id}/transitions`: expected_version, operation,
  note, optional evidence_refs, due_at, assignee_user_id.
* `GET /corrective-actions/{id}/history`: after_version/limit, immutable snapshots.
* `GET /admin/workflow/action-metrics`: as_of and measurement_group; maximum
  2,000 records, no future cutoff, historical snapshots reconstruct exact state.

Operations: report (assigned/returned -> reported), confirm (reported ->
confirmed), return (reported -> returned), amend (assigned/returned only),
display_overdue, check_overdue. Mutations require Idempotency-Key 8..100 characters
using letters/digits/`_.:-`, and optimistic expected_version. Replays are immutable;
conflicting keys or old versions return 409. Confirmed records cannot be altered.
Deadline/assignee amendments require reasons. Changed deadlines start a new
overdue observation episode; prior deadlines and observations remain in history.

Reading/listing never records first display or human check. The caller explicitly
reports a displayed overdue item through display_overdue; check_overdue requires
an administrator's explicit note. Neither is allowed before the deadline, and
first timestamps cannot be overwritten. The frontend must connect real display
and deliberate check actions; an automated verification is not a human field test.

KPI 12 distinguishes unconfirmed overdue work from performed reports. KPI 13
uses first-display delay as defined by the supplied KPI PDF, explicitly labeled
as a display proxy rather than actual human discovery. Explicit human-check
delay is a separate detail; neither signal verifies independently observed
discovery. Calculation version is `2026-11-17-display-delay-v3`. KPI 14 measures final
confirmation minus the current performance report; earlier returned reports are
preserved in history. Cohorts default to inherited unclassified; automated
checks use verification. No real-world effectiveness claim follows from these
technical tests. Existing account workflow tables are reused; business revisions
are unchanged. Schema and backups follow ASSESSMENT_REQUEST_WORKFLOW.md.
