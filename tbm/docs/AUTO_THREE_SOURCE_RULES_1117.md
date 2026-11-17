# TBM automatic output verification — 2026-11-17

## Result and scope

The service automatically selects official source actions using the existing local Qwen 2.5 7B model, constructs source-rule education, saves the unmodified service preview into MySQL, and exports an image-bearing PPTX. This is **source-rule education**, not successful free-form LLM accident-scenario generation or expert validation. Frontend and analyst code were not changed.

The former prose path repeatedly produced unsupported claims, mixed conditions between different source actions, incomplete sentences, and instructions copied into education text. Rejecting those outputs was correct. Do not disable those checks. The default service path now avoids speculative prose: source methods and citations are attached by the server, and export revalidates exact source identity. The free-form prose function remains separately testable but is not used by the default service.

## Changes

- Existing LLM selects known action IDs; no invented safety measures are accepted.
- Server attaches exact official rules, source metadata, source-derived review instructions and procedural confirmation questions.
- Returned `generation=source_grounded_rules`, `generated_fields=[]`, `model_role=select_source_actions_only`, and `model_generated=false` distinguish selected sources from authored prose.
- PPT headings identify source-rule education rather than generated accident scenarios. Existing original stick-figure diagrams remain embedded.
- Preview stores the complete source snapshot and hash. Save cannot substitute newly acquired corpus content; stale validation versions require a new preview.
- Export rechecks source-rule identity and blocks modified source connections.
- Original scenario wording “수동 운반 대차” is recognized as a manual cart, including negation handling, and uses the cart diagram.
- Existing logistics corpus/runtime improvements were retained as a reviewed baseline; source PDFs, DB backups, traces, credentials and user exports are excluded from this commit.

## Verification

Backend regression suite: **58 tests passed**.

Real acceptance run: `tbm/tests/auto_three_scenarios.py` against the isolated loopback validation API, existing MySQL database, and existing Qwen 7B model. No fake provider, manually edited education text, or substituted work conditions.

Original scenarios: [experiment scenarios](https://github.com/kiminiai/industrail-safety-ai/blob/docs/experiment-report/실험준비/실험_시나리오.md).

| Scenario | Rules | Embedded diagram | Slides | Generate/save/reload/export |
|---|---:|---|---:|---|
| 이동식_선반_재고정리 | 3 | manual_carry | 7 | PASS |
| 수동_대차_물품운반 | 3 | handcart_transport | 7 | PASS |
| 롤테이너_운반적재 | 3 | rolltainer_loading | 7 | PASS |

Verified: unmodified preview saved; repeated request is idempotent; saved snapshot equals reloaded snapshot; exported rules/questions/checks match saved content; exactly one correct image is embedded in each file; source hashes and version metadata are preserved in notes.

## Limits

This run validates the isolated service API, not deployment to the shared team endpoint. It does not establish coverage of every hazard or expert approval. Source selection remains model-assisted and requires onsite applicability review. The default output does not claim to generate accident narratives.

PowerPoint rendering/opening was attempted but the application/COM session was blocked by an existing dialog; computer-use approval subsequently timed out. Structural PPTX/image checks passed, but final rendered visual inspection and confirmed native opening were not completed.
