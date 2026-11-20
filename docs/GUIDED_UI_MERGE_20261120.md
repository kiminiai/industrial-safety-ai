# Mobile input and latest frontend integration

The mobile-input branch and latest team frontend merge without file conflicts.
The integration is isolated from production and from the original team preview.

| Version | Work input | Risk-control editor |
|---|---|---|
| Latest team 20c1c32 | Free text | Two internal steps |
| Mobile-only 52b6c39 | Work/equipment, conditions, confirmation tabs | Earlier editor |
| Merged product code 7ee009f | Three tabs | Latest two-step editor and step display |

Team comparison: https://desktop-dvrjegp.tailf0cb1c.ts.net:9446/
Use the top controls for risk-assessment input, TBM input and risk-control
editing. The left frame can switch between the two merge parents. All API
responses there are synthetic: no real model, business database or production
proxy. The previous 9443 comparison remains its original 9a78aac versus 52b6c39
view. The new comparison passed browser checks for all three views with no
runtime errors. Current team access was checked from the host; this is not an
independent second-device test.

The separate real-integration test uses an independent MySQL 8.4 process on
18306 with empty development schemas, actual E5 on 20 synthetic risk rows, and
an independent local Qwen2.5-7B process on 18282. It does not call production
models, use production accounts or write production databases. Google Fonts
requests are blocked. Main API code is the pinned 1af776d production-equivalent
code with injected isolated dependencies. This is a functional test, not
quality validation on the 2,608 enterprise rows.

Frontend Node tests: 54 passed; production build passed. Actual model-generated
assessment candidates, two-risk editing, saved-version readback and worker
Excel/CSV downloads passed. The real TBM test exposed an existing generation
validation issue; a separate v16 development fix preserves strict checks and
is tracked in the TBM candidate branch. Final actual save/output and event
reconciliation results are appended after completion.

Telemetry coverage is the existing assessment four-step and TBM three-step
contract. New input-tab and inner risk-substep transitions/dwell are not
separately instrumented. Their use is included in the parent step activity;
do not claim tab-level funnel or dwell measurements.

The private configuration and event IDs stay outside Git. Run the portable
browser check only with explicit GUIDED_ISOLATED_RUNTIME and GUIDED_TEST_OUTPUT.
It refuses an environment not labelled isolated MySQL. No real credentials are
embedded in the test. Production deployment, restart and automatic-start
changes are outside this verification and remain on hold until the ongoing
team test ends.

## Final real-integration result

The final isolated MySQL 8.4.13 browser run passed both workflows. Assessment
generation returned two candidates in 17.103 seconds; the two-risk editor,
save v1, immutable readback and worker XLSX/CSV downloads passed. TBM generation
using development candidate cc2d44d returned education_ready=true in 272.176
seconds; save v1, readback, management-list access and an eight-slide PPTX passed.
These are a single development run with a previously warmed two-thread local
model, not a production average or a measured UI improvement.

All 106 browser-acknowledged events exist in the dedicated development MySQL
with matching attempt, UI/flow version, stage, active and wait fields. Duplicate
event IDs: zero. Funnel API equals direct DB aggregation: assessment four steps
and TBM three steps each have one observed start and one ordered completion.
Assessment attempt-to-version links and TBM immutable measurement-context
links match the saved results. Files were parsed and checked, not just tested
for HTTP 200. The generation failure evidence remains separate: 38 TBM events,
one error and zero completions for the preserved failed attempt.

Deployment remains held. Needed decisions/checks include team test completion,
joint frontend review, deploying the v16 TBM candidate with its expected version,
older prepared-preview regeneration and saved-document compatibility, and
deployment-time smoke/rollback checks. Existing parent-step telemetry does not
measure individual input tabs or inner risk substeps. No official quality score,
actual-participant KPI, or full 17-KPI result was inferred from this synthetic run.
