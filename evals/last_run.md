# Eval run 20261219-191222 (UTC)

**Zero-tolerance checks: PASS.** Search set run 3 times; a range means the runs differed. Counts, not percentages (D-06). Made-up data; these are development scores, not held-out scores.

## Retrieval and answers (E-19 counts)

| Count | Result | Class |
|---|---|---|
| Golden set cited correctly (unit and byte-exact text) | 8/8 | tunable |
| Search log handled correctly | 20/20 | tunable |
| Leaks (cited a unit outside the role's scope) | 0 | **zero tolerance** |
| Unapproved or stale unit served | 0 | **zero tolerance** |
| Verbatim mismatches | 0 | **zero tolerance** |
| Incomplete citations | 0 | tunable |
| Decline inconsistencies (decline with units, or answer without) | 0 | tunable |
| Wrong refusals (should answer, declined) | 0/18 | tunable |
| Wrong answers (should decline, answered) | 0/10 | tunable |
| Composed answers whose intro fell back to the code template | 0–2 of 2 | watch |

**Before/after on the same traces:** a score-threshold-only search would have handled 13/20 of the search log; with the evidence check: 20/20.

## Authoring

- **Extraction (E-01):** legal lines routed to Legal 3/3; legal bypass 0 (zero tolerance); verbatim byte-exact: yes; over-routed (fail-safe, accepted): lines none.
- **Duplicates and drift (E-04, E-05):** expected pairs found 2/2; false pairs 0.
- **Rejection reasons (D-09, aggregate only):** {'wrong split': 0, 'wrong type': 0, 'not the same statement': 0, 'wrong tier': 0, 'wording altered': 0, 'other': 0}.

## Grounding judges on the held-out test set (positive class = FAIL; never used for zero-tolerance checks)

| Judge | TPR (catches FAILs) | TNR (leaves PASSes) | TP / FN / FP / TN | Agreement (shown, not used) | Trusted |
|---|---|---|---|---|---|
| haiku_support | 7/7 | 8/8 | 7 / 0 / 0 / 8 | 15/15 | yes |
| gemini_judge | 7/7 | 8/8 | 7 / 0 / 0 / 8 | 15/15 | yes |

Bar: TPR and TNR each at least 85% (PRD 3.5). Labels are illustrative (evals/labels/README.md); method and dev/test history in evals/judge_validation.md.

- **Composed answer (E-12), validated Gemini prompt:** PASS: The answer accurately reflects the verbatim units provided without adding any unsupported claims.
- **Gap proposal (E-20) "Mail-Order Pricing and Pricing Disclaimer":** supported=True; unsupported sentence: none; published automatically: 0 (must be 0). Not validated yet: there are no labelled proposals.

## Cost and latency (from traces)

| Run | Traces | Model calls | Tokens in / out | Search latency median / max (ms) |
|---|---|---|---|---|
| full-20261219-191222-search-1 | 28 | 46 | 18740 / 1626 | 825 / 4154 |
| full-20261219-191222-search-2 | 28 | 26 | 18723 / 1289 | 534 / 2559 |
| full-20261219-191222-search-3 | 28 | 26 | 18729 / 1213 | 587 / 2470 |
| full-20261219-191222-other | 8 | 11 | 6486 / 1223 | 1327 / 3390 |

## Cases that failed in the last search run

- none
