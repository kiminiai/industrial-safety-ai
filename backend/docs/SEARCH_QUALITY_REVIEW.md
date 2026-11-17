# Search quality review, 2026-11-17

Existing POST `/api/v1/search/risk-candidates` keeps the E5 Top20 / whitespace grouping / Top5 ranking unchanged.

Additive response fields:

- `diagnostics.documents`: original document ID and rank, group representative, disposition (`selected_group`, `excluded_by_user`, `candidate_limit`). A selected supporting document belongs to the returned group; it is not necessarily the representative.
- `diagnostics`: duplicate count and largest group size. Scope is retrieved pool only. No statement about unseen documents or relevance.
- `items[].evidence_guidance`: current/additional measure fields missing within the pool, review actions, unreviewed condition alignment, automatic adoption disabled. Available measures are reference evidence, not verified current site measures.

No client changes required. These fields do not enforce an approval workflow or automatically detect semantic mismatch. They enable inspection; no new production corpus or ranking is enabled.

## Diagnostic findings

Read-only audit of 2608 original rows / 2501 search documents and four NEW diagnostic queries (not the original nine-query replay):

- Shelf collision: Top20 contains three risk strings with 15/2/3 documents. Equipment/structure collision first occurs at rank56, eighth unique risk in Top100. It is only partially related to the requested worker collision.
- Pool100 alone does not recover it into Top5. A manually specified condition-query 50/50 similarity experiment moves a partial reference into Top5 but also changes unrelated candidates; no consistent improvement on other queries. Do not deploy this heuristic.
- DOC-01101 already contains wheel-locking/level-ground measures for a tilting mobile storage device. Do not claim the whole corpus lacks wheel-lock evidence. Explicit imbalance/slope rolling conditions remain unsupported by the lexical audit; this is not proof of semantic absence.

## External sources for a separate trial corpus

- KOSHA service basic safety training, PDF pages43-46: https://www.kosha.or.kr/kosha/data/servicebasis_data.do?articleNo=240856&attachNo=117364&mode=download
- NLIC warehouse safety manual, printed pages48-50: https://www.nlic.go.kr/nlic/file_upload/menual.pdf

Sources describe balanced loading, wheel/stopper checks and slope operation. NLIC is old guidance, not current legal verification. Individual reuse permissions and current applicability require review before production ingestion. Source text was inspected; visual fetch failed. No external PDF content has been copied into the production corpus.

## Remaining validation

Stage a separately identified, permission-reviewed reference corpus; compare the same queries and unused queries; record A_v3 rationale. No expert labels or improved P@5 are claimed. Smart-search requests still require a data.go.kr key.

## Implemented supplemental source discovery

`external_references` is now returned separately by the candidate API. This is an original, bounded index of official source links/page annotations, not a copy of PDF text or a merged vector corpus. Only the KOSHA training source above is enabled; the older NLIC source is not enabled.

Supported topics: cart/rolltainer uneven loading; wheel/stopper and slope-operation source discovery. Ambiguous negation is conservatively withheld. Source pages are 1-based PDF pages, not printed page labels. No automatic condition safety judgement or measure adoption. This is not an exhaustive natural-language parser.

`scripts/compare_external_references.py` exports before/after discovery coverage for saved E5 traces. It does not score expert relevance or improve the original P@5. API tests check company candidates remain identical with this source index disabled.

### 11/17 comparison outcome

Saved actual E5 traces: four diagnostic queries. Supplemental source-topic links were absent before; after, three queries (manual-cart imbalance, rolltainer imbalance, slope/wheel-unfixed rolltainer) have source links. Shelf-worker collision has none. Company ranking remains unchanged. This is 3/4 discovery coverage on these selected cases, not accuracy or independent benchmark performance.

Separate phrase/regression checks include five initial positive paraphrases, one explicit not-fixed paraphrase, and seven unrelated/ambiguous negatives. They test the bounded matcher contract, not general model quality. Current retrieval/evidence/diagnostic/HTTP suite: 47 passed, including pinned analyst grouping parity. No frontend/analyst source changes.
