# Issue #18, item 4 only — TBM generation failure response

Scope: `/tbm/api/preview` server failures at the existing team and QR gateway boundaries. No frontend files, source ranking, model prompts, generation validation rules, or TBM document contents change.

- HTTP 500/502/503/504 remains a failure, never a successful lesson or save.
- A failed content/citation check returns: `교육 내용과 관련 근거를 확인하지 못해 자료를 생성할 수 없습니다.` plus a short `TBM-…` error ID.
- Timeouts and server-unavailable failures have separate short messages.
- The existing frontend `detail` string contract is retained. Internal validation sentences and source/action identifiers are not sent to the browser.
- Bounded upstream diagnostics and the correlation ID remain in the private local gateway log. Request bodies, authentication headers and cookies are not logged by this change.
- Other routes, successful previews, and 401/403/422 responses remain unchanged.
- Legacy TBM session tokens still route to their original workers. Responses from these workers are also normalized at the public-facing boundary.

The reported failure was a content/citation validation rejection. This patch does not weaken validation or claim every generation attempt will succeed. The screenshot's input was incomplete, so full input equivalence must not be asserted from an unrelated successful example.

Tests: `tests/test_issue18_tbm_error.py` plus existing continuity/public-session/rollout tests. Tests cover long validation details, timeout/server failures, private correlation logging, unchanged success/validation/auth responses and old TBM tokens.
