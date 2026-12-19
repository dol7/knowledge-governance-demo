# Eval run 20261219-184909 (UTC)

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
| Composed answers whose intro fell back to the code template | 1–2 of 2 | watch |

**Before/after on the same traces:** a score-threshold-only search would have handled 13/20 of the search log; with the evidence check: 20/20.

## Authoring

- **Extraction (E-01):** legal lines routed to Legal 3/3; legal bypass 0 (zero tolerance); verbatim byte-exact: yes; over-routed (fail-safe, accepted): lines [[1]].
- **Duplicates and drift (E-04, E-05):** expected pairs found 2/2; false pairs 0.
- **Rejection reasons (D-09, aggregate only):** {'wrong split': 0, 'wrong type': 0, 'not the same statement': 0, 'wrong tier': 0, 'wording altered': 0, 'other': 0}.

## LLM judge (Gemini; never used for zero-tolerance checks)

- **Agreement with hand labels:** 10/10 (trusted; bar 9/10, the PRD's 85%). Disagreements: none.
- **Composed answer (E-12):** supported=True, readable on a call=True; unsupported sentence: none.
- **Gap proposal (E-20) "Mail-Order Pricing and Whether the Pricing Disclaimer Differs":** supported=True; unsupported sentence: none; published automatically: 0 (must be 0).
- **Labels revised after reviewing disagreements** (2 items; first agreement 8/10). Reasons are kept in golden/judge_labels.json.

## Cost and latency (from traces)

| Run | Traces | Model calls | Tokens in / out | Search latency median / max (ms) |
|---|---|---|---|---|
| full-20261219-184909-search-1 | 28 | 46 | 18550 / 1096 | 672 / 2132 |
| full-20261219-184909-search-2 | 28 | 26 | 18551 / 1412 | 542 / 3782 |
| full-20261219-184909-search-3 | 28 | 26 | 18551 / 1082 | 788 / 2158 |
| full-20261219-184909-other | 18 | 21 | 7571 / 1851 | 944 / 2992 |

## Cases that failed in the last search run

- none
