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
