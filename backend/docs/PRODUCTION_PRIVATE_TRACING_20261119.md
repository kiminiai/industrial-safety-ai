# Operational tracing, with business contents excluded

This deployment explicitly enables the reviewed `app.private_tracing` adapter.
It does not enable LangChain/LangSmith SDK auto-instrumentation. The remote
allowlist remains the official LangSmith HTTPS REST endpoint and the existing
`safemate-private-dev` project. The project name is historical; production timing
must be distinguished from earlier synthetic development measurements by time
and trace ID.

Only fixed stage names, internally generated random trace/span IDs, parent
relationships, UTC timestamps, numeric duration, and closed outcome codes leave
the host. Inputs and outputs are empty. No query, prompt, company passage,
account name, password, business document ID, request header, traceback or raw
exception is exported. Authentication uses the existing private key file outside
Git and OneDrive. API and TBM worker environments receive only an explicit file
reference. Frontend bundles are unchanged.

`runtime-paths.json` opts in using `private_langsmith_enabled`,
`private_langsmith_key_file` and `private_langsmith_receipt_file`. The last is a
private local content-free acceptance journal; it never stores the API key or
request/response bodies. Admission, asynchronous queue limits, delivery timeout,
fixed schema and bounded shutdown remain enforced.

Parallel rollout uses API 8003, gateway 8045, continuity router 8046 and traced
TBM worker 8047. Existing 8040 and 8041 TBM tokens retain their original worker so
an in-flight preview is not invalidated. Those old-tab requests remain untraced;
refresh/new TBM sessions use 8047. No frontend source or analysis code changes.
Rollback is the prior HTTPS target 8044; existing workers are not terminated.

Separate TBM branch is based on the deployed v14 fixed build (8971995), with only
tracing hooks and composed lifespan initialization added. It does not introduce
v15 semantic/output changes. Production verification results are recorded after
deployment; unit tests alone do not prove production ingestion.

## Verified production result (2026-11-19 KST)

Deployment: main API/gateway `1af776d`, TBM `0f4dd64`. Actual team HTTPS
requests used synthetic work descriptions with the configured local production
models, not mocked responses. Search and both generation routes returned 200;
TBM returned `education_ready=true`. This is one trial per generation, not a
production performance average or a result from the four-person user test.

| Stage | Server span duration |
|---|---:|
| Assessment search | 924.576 ms |
| Nested retrieval | 814.590 ms |
| Assessment generation | 13,234.152 ms |
| Nested model | 13,127.320 ms |
| TBM reference search | 2.967 ms |
| TBM preview generation | 207,361.967 ms |
| Nested TBM model calls (7) | 41,896.067 / 25,334.163 / 41,469.760 / 17,666.423 / 29,973.294 / 19,232.340 / 31,739.311 ms |

Nested times are included in their parents; do not sum both. HTTP round trips
were 938.627 / 13,243.139 / 15.901 / 207,376.507 ms respectively. All 26 start/end
events for 13 spans received accepted delivery receipts. Parent-child links and
timestamp/duration agreement were checked. The authenticated LangSmith detail
screens were directly inspected: assessment 13.23 s / model 13.13 s; TBM 3.46 min
and all seven model calls; both screens show **No inputs / No outputs**.

All 16,271 baseline step-event rows, event contexts and attempt links were
preserved. Three served frontend file fingerprints were unchanged. Existing
login remained valid across cutover. No frontend code was edited.

Startup configuration was persisted with private key-file references, but a
combined new supervisor/scheduled-task execution was rejected by automatic
approval review because duplicate running services could conflict. No rejected
process was started and no workaround was used. Current operational tracing is
verified; startup execution/reboot recovery is **not** newly verified.

The separate 2026-11-19 KST test-account export uses the four-account supplied
roster and active login DB server `received_at` dates. At 21:38:35 KST there were
426 events from two roster accounts: 4 explicitly marked automatic-verification
events in a separate exclusion file and 422 account events requiring participant
confirmation. No other users or historical days are included. CSV/JSON, cohort
counts, README, SHA-256 and ZIP integrity were verified; account names,
passwords, user IDs and company text are excluded. These are account-scoped
observations, not proof that all four participants completed testing.
