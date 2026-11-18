# Service and saved-review telemetry — 2026-11-18

## Connected screens

AppLayout owns `flow_id=service` for these static measurement codes. Assessment creation and both TBM routes retain their existing trackers and version contracts.

| Route | step_id | page_id |
|---|---|---|
| /homepage | home | home |
| /assessments | assessment_list | assessment_list |
| /assessments/:id/history | assessment_history | assessment_history |
| /assessments/:id/reviews/:version | saved_review | assessment_saved_review |
| /kpi | kpi_measurement | kpi_measurement |
| /observations/new | work_observation | work_observation |

Entry and exit emit page and step events. Opening task details and evidence emits `review_expand_task` and `review_open_evidence`. Common navigation, list edit/history/export, KPI calculate/save/load/download, observation start/stop/save/new/download, and explicit AI measure adoption use static button targets. User text and document identifiers are excluded from generic event payloads.

Active time excludes inactive tabs/windows and requests wrapped in `telemetry.wait`; elapsed and API waiting time remain separate. Expanding details is an interaction, not proof that somebody read or approved the document. Incomplete visits are not completed tasks.

## Exact saved revision link

After a saved revision is successfully loaded, the client queues `{attempt_id, assessment_id, assessment_version}`. It first waits for Batch event ACKs, then POSTs `/api/v1/telemetry/review-links`. The backend requires the user's existing service/saved_review/assessment_saved_review context and immutable saved revision. Failed link delivery persists for retry in the same account's session storage. Logout cannot deliver it as another user. A matching response is required before queue removal.

A linked review is not an approval, completed review, quality score or measured activity. Collection is enabled for administrator, worker and developer; KPI/observation analytics remain developer-only. Existing export permissions remain unchanged.

## Validation

- Node tests: 43 passed, including page exit, timing, cancelled requests, event ACK gating, persisted retry, owner separation, invalid revision/rebinding, mismatched response retention.
- Production-build browser tests: three roles, review interactions, normal navigation exit, API wait separation, failed link retry, no document text/ID leakage; observation and KPI clicks.
- Existing AI target and KPI browser regressions passed.
- Live staging through the real API: administrator 22, worker 22, developer 53 events exactly matched MySQL, including separate observation/KPI test. Three review links matched exact saved versions. Observation and KPI records persisted.
- Existing AI proposals remained separate until explicit adoption; saved/reopened content and actual Excel/CSV contents verified. Source model output unchanged; no new model calls.
- React TBM search/review/save/reopen/revision/download, versioned event collection and saved-attempt link regression passed (synthetic TBM responses, real collector).

All automated live records use the verification group or explicitly synthetic protocol. These are technical delivery checks, not evidence of user KPI improvement.

Run `node --test tests/*.test.mjs`, `npm run build`, and `node tests/service-review-telemetry-ui.cjs`. Live tests use private local credentials and retain their proofs outside the repository.
