# Approved assessment report drafts v1

WBS 79 backend foundation. The company result-report template has not been
provided/confirmed. The CSV is explicitly provisional; it does not satisfy that
unconfirmed layout or represent a finalized company report. Keep WBS 79 partially
complete until the actual template and output format are validated.

All endpoints require an administrator. Paths use `/api/v1`.

* POST `/assessment-reports`: title, approved_request_ids (1..50 distinct IDs),
  commentary (optional, up to 10,000 characters). Every request must currently be
  approved by a human. Missing selections fail the entire request with 404;
  unapproved selections return 409; duplicates return 422. Maximum 3,000 risk items
  and 8 MiB of snapshot data. Sources are the exact approved immutable versions,
  including request approval version/time. No source text or approval is changed.
* GET `/assessment-reports`: paginated summary list (limit/offset).
* GET `/assessment-reports/{id}`: current draft including frozen selections.
* GET `/assessment-reports/{id}/revisions/{version}`: immutable past report.
* POST `/assessment-reports/{id}/amendments`: expected_version, title, commentary,
  correction_reason. Appends a version; source selections cannot change. To change
  selection, create a new draft. Actor/time/reason and past content are retained.
* GET `/assessment-reports/{id}/export.csv?expected_version=N`: exports the exact
  report version and requires ASSESSMENT_CSV_EXPORT_ENABLED=1. Includes report,
  approval request, assessment and risk IDs/versions and the provisional format ID.
  Text is escaped against spreadsheet formula injection. The authenticated file
  contains selected confidential source content; keep exports private.

New reports use provisional CSV v2, which includes the editable report title and
commentary. Existing v1 reports retain their original 15-column export so a new
formatter does not silently rewrite an old report's CSV. Source fields and
approval metadata are unchanged in either format.

Mutations require Idempotency-Key, and amendments use optimistic version checks.
Same key/content returns the original response; conflicting reuse returns 409.
Account workflow tables store snapshots/events; business source remains unchanged.
Reports are drafts. An approval snapshot proves the recorded document-review
state at creation, not present-day approval, actual implemented safety measures,
accident risk reduction or legal compliance. Subsequent reopening of source
approval does not rewrite old reports. No automatic notifications are sent.
