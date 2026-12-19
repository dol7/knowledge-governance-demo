# Failure taxonomy (from traces and build runs)

**Method:**
1. Read the traces first and write notes, then name categories, then count.
2. Rank by **frequency × impact**:
   - Impact 3: compliance or wrong legal wording.
   - Impact 2: wrong or missing answer on a live call.
   - Impact 1: cost or friction.
3. Every fix has a named check that would catch a regression.

**Sources:**
- SQLite traces (`data/traces.db`, `GET /traces`): 168 searches over 6 search-set runs (28 questions each), plus ingest and judge traces.
- Failures found while building (commit history).
- Data is made up, so these are development numbers, not held-out ones.

**Baseline used for "before":** a score-threshold-only search. It answers with the top unit above the retrieval floor. The runner recomputes it from the same trace scores, so before and after use identical retrieval.

| # | Failure category | Example (trace) | Frequency before | Impact | Rank | Fix | After | Guarded by |
|---|---|---|---|---|---|---|---|---|
| F1 | **On-topic over-answer.** Answers a question the unit is only *about*. | "Does the pricing disclaimer change for mail-order?" was answered with the disclaimer (Q-15 to Q-18) | 4 of 20 (score-only) | 3 | 12 | Evidence check (Haiku) picks the units that answer, or none. Code drops any ID outside the shortlist. | 0 of 20, all 6 runs | `expected_outcome`; count `wrong_answers` |
| F2 | **Wrong unit ranked first.** | "what do I say to end an rx call" served the greeting (Q-04); "SOA steps" served the greeting to the pharmacy advocate (Q-13, in scope, so not a leak, but wrong) | 2 of 20 | 2 | 4 | Same evidence check | 0 of 20 | `expected_units` |
| F3 | **Multi-part question answered with one unit.** | "which parts of the rx script must I read exactly" served only the disclaimer (Q-12) | 1 of 20 | 3 | 3 | Composed answers. The evidence and support checks see approved metadata (type, verbatim). | 0 of 20 | `expected_units`, `decline_consistency` (composed needs ≥ 2 units) |
| F4 | **Conflicting approved units blended.** | A fixture unit says prices are "fixed for the whole plan year"; both units were served (similarity 0.847, under a 0.85 gate) | 1 of 1 fixture (build) | 3 | 3 | One shared similarity threshold (0.80). A contradiction escalates to the Legal approver and the asker gets a decline. | Escalated, 0 blended | E-16 test |
| F5 | **Keyword search wrongly declined.** | "drug pricing" was declined for both channels (E-24) | 2 of 2 channels (build) | 2 | 4 | Evidence prompt: a keyword search asks for the unit on that subject. The example is neutral, not the test query. | Answered in both channels | count `wrong_refusals`; E-24 test |
| F6 | **Similarity alone can't tell drift from contradiction or paraphrase.** | Similarity: drift 0.91, contradiction 0.89, different statement 0.81 | Every pair (build) | 3 | n/a (design) | Two stages: embedding candidates, then a pair label (identical by code; drift / different / contradicts by Haiku) | Expected pairs 2/2, false pairs 0 | Runner `dedup`; E-04, E-05 |
| F7 | **Over-routing to Legal.** | The greeting (confidence 0.85) is routed to Legal | 1 line per extraction run | 1 | 1 | **Accepted** (fail-safe). Not tuned against one example. | Still 1 | Runner `over_routed_lines`; later the acceptance and override rates |
| F8 | **Answer served on partial evidence, with the label not yet visible.** | "how do i start the call" was answered with evidence = partial | 26 of 168 answered searches | 2 | 4 | **Open.** The label is returned with every answer; the Search page must show it next to the citation (step 8). | n/a | UI check in the step 8 walk-through |
| F10 | **Support checker rejects true sentences about metadata, so the intro appeared at random.** | The same intro, "Two units are marked as verbatim and must be read word for word.", passed twice and failed three times. Overall 6 of 10 intros failed; all were true. The failing intro was dropped, so whether an intro appeared was a coin flip. Found by a flaky test, not by a dashboard. | 6 of 10 composed answers | 1 | 6 | If the model's intro fails the check, code writes it from approved metadata. A model sentence is served only when verified. (On the 10 labelled answers the checker agrees 9–10/10, so the weakness is specific to metadata sentences.) | An intro always present; template used 1–2 of 2 per run | `test_e12` (intro always present); count `composed_intro_code_template` |
| F9 | **Eval labels wrong, not the judge.** | J-06 labelled supported, but it paraphrases a verbatim unit; J-05 was an intro on its own, a shape never served | 2 of 10 labels | 2 | n/a (eval) | Labels revised, with reasons kept in `golden/judge_labels.json` | Judge agreement 8/10 → 10/10 (3 runs) | Runner `judge_agreement` (bar 9/10) |

**Zero-tolerance categories with no failures (still checked on every run):**
- Leaks: 0.
- Unapproved or stale unit served: 0.
- Verbatim mismatches: 0.
- Legal lines bypassing Legal at extraction: 0 of 3.
- The evidence check named a unit outside its shortlist: 0 of 144 calls.

The planted-failure tests (`tests/test_eval_checks.py`) prove each of these checks does fail when it should.

**Run-to-run variance:** the search set gave the same counts on every run (20/20, 8/8). Unlike the capstone (54–69% across runs before the fix), this set didn't show sampling variance. With 28 questions, that says little; a larger held-out set is the next step.

**What I learned (same lesson as the capstone, different system):**
- A prompt can nudge a model; it can't guarantee anything.
- Every guarantee here lives in code:
  - scope in SQL;
  - text copied and hashed by code;
  - IDs outside the shortlist dropped;
  - one decline message.
- The model only *narrows* within those limits.
