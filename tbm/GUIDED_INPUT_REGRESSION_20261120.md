# Guided-input forklift access-condition regression

The guided-input work description selects forklift reference
`156775997-p4`. With source action 8, actual local-model trials on v14 and v15
failed closed: a noun phrase or the safe condition "unauthorized people do not
enter" was incorrectly offered as a hypothetical hazard. The application
returned 502 and did not save or emit a completion. A separate development
MySQL check found 38 acknowledged TBM events, one error and zero flow completions
for the preserved v15 failed attempt.

The v16 change is bounded to a source instruction containing forklift, hazard
zone, unauthorized people and an explicit access prohibition. Only its direct
hypothetical violation is offered as a condition candidate. It is not a claim
that anyone actually entered the site. The exact original instruction,
consequence validation and independent evidence audit remain. Audit rejection
and safe-condition inversion still fail after the bounded retries.

Full TBM regression: 110 tests and 9 subtests passed, no failures. A subsequent
actual model trial with the same guided description returned an education-ready
preview in 272.957 seconds. The old browser test then stopped because it tried
to click a next button after the current UI had already moved to review.
This selector failure is separate from generation validation. The final
save/download/event reconciliation is recorded in the integration report.

Development candidate: cc2d44d; production is unchanged. This is based on the
deployed tracing branch plus the previously developed v15 fix and this v16
access-rule constraint. Deployment needs matching expected education-version
configuration. Do not rewrite existing v14/v15 saved documents. An in-progress
prepared preview from an older composition version must be regenerated when
the generation version changes. Existing saved-document/export compatibility
must be checked at the deployment boundary.

## Final end-to-end development verification

Candidate cc2d44d completed the same guided forklift description through real
model generation (272.176 seconds), API save v1, immutable readback and actual
browser PPTX download (129,229 bytes; eight slides). Browser/DB/funnel
reconciliation passed with the merged frontend. The complete workflow evidence
has 106 acknowledged browser events, with one ordered assessment completion
and one ordered TBM completion in isolated MySQL 8.4.13. These are synthetic
development records. No production deployment, DB changes, model requests or
real-user success claims are part of this result.
