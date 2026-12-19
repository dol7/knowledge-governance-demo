# Failure taxonomy (from traces and build runs)

## Recount from the labelled traces (source of truth)

**Labels:** `evals/labels/trace_labels.csv`, 56 traces, each with a note, a PASS/FAIL and a category. They are illustrative, drafted by Claude, owner to review. The 28 eval questions were run twice: evidence check off ("before"), then on ("after"). Reproduce with `python -m evals.recount_taxonomy`.

| Arm | PASS | FAIL |
|---|---|---|
| before (evidence check off) | 18 | 10 |
| after (evidence check on) | 28 | 0 |

| Rank | Category | Labelled FAILs | Impact | Frequency × impact | Code check tied to it |
|---|---|---|---|---|---|
| 1 | **F1** Answers when nothing in scope answers | 6 | 3 | 18 | `expected_outcome` |
| 2 | **F3** Multi-part question answered with one unit | 2 | 3 | 6 | `expected_units` |
| 3 | **F2** Wrong unit ranked first | 2 | 2 | 4 | `expected_units` |
| watch | **F8** Answered on partial evidence | 0 (4 passes flagged) | 2 | n/a | Shown on the Search page next to the citation (step 8) |

**Code checks against the labels** (positive class = FAIL): TPR **10/10**, TNR **46/46**.
- Caveat: the checks and the labels share the same answer key (the expected results in the search log and golden set), so this shows consistency, not independence.

**The agreement trap, on these labels:** an always-PASS judge agrees on **46/56**, with TPR **0/10**.

**Labels against the first taxonomy (the "only now, compare" step):** 1 of 10 failures differs.
- Q-13 ("SOA steps" asked by the pharmacy advocate) was F2 (wrong unit) in the first draft.
- Labelled trace by trace, it's **F1**: nothing in her scope answers it, so any answer is an over-answer.
- F1 rises from 5 to 6, and F2 falls from 3 to 2 (Q-04 and G-02).

**F10 update:**
- Validating the support checker (`evals/judge_validation.md`) showed production was running an *unvalidated* configuration: a different output shape, checking the intro on its own.
- Switching to the validated prompt and shape raised the true-intro pass rate from 4–5/10 to 9/10.
- The code-template fallback stays.

**F8 update (step 8):** the Search page now shows the evidence label next to every citation (Evidence: strong / partial), and a warning line when it is partial. Member chat does not show the label; it shows approved text and the citation only.

## Found in the UI walk-through (step 8), not yet in the eval set

**F11 candidate: a reworded multi-part question loses a part, and the evidence label still says strong.**
- Trace: Tasha asks "which parts of the script must I read word for word". The eval set asks the same thing as "which parts of the rx script must I read exactly" (Q-12, G-05), which passes.
- Served: Closing (U-RX-003) only, evidence **strong**. Expected: Pricing disclaimer (U-RX-002) and Closing. Same result 3 of 3 runs.
- Why: the disclaimer scores 0.318, just under the 0.32 floor, so it never reaches the shortlist. The evidence checker only sees what retrieval hands it, so "strong" means "strong among the shortlist", not "complete".
- The words "word for word" describe the verbatim metadata, which retrieval does not score; only the unit text is scored.
- Category: F3 (multi-part answered with one unit), caused by retrieval, not by the evidence check.
- Lesson for the eval set: one wording per intent hid this. Paraphrases of the multi-part questions belong in the next held-out set.
- Fix options, not applied: score verbatim metadata ("must be read word for word") along with the text, or let a question about reading rules pull every verbatim unit in scope. Either one changes scoring for every question, so it needs the full search set re-run and re-labelled before and after.

## Found by the brief's scenario run (`evals/scenario_last_run.md`); F12, F13 and F14 fixed

The scenario starts from documents only, so the units, titles and tags are extracted by Claude, not hand-written as in the
baseline. Three runs: **47, 44, 44 of 48 checks**. Every governance check passed in every run (Human only 13/13, nothing
unapproved served, verbatim exact, scope never leaked, the revision reached every channel). The failures are search quality:

| Candidate | What happened | Runs | Category | Why the eval set missed it | Fix option (not applied) |
|---|---|---|---|---|---|
| **F12** Plan terms don't reach the evidence check (**fixed**) | Leo's "what are the SOA steps" declined although the SOA unit scored 0.70 | 0 of 3 passed (declined 5 of 5 in a probe) | wrong refusal (E-14) | The baseline unit's hand-written title contains "SOA"; the extracted title says "scope of appointment" only. Synonyms expand the query for retrieval, but the evidence checker sees the raw query | Give the evidence checker the expanded query ("SOA = scope of appointment") |
| **F13** The gap queue mixes three kinds of "no answer" (**fixed**) | Questions declined before approval (S02) and out of scope (S07) were grouped with a real gap, and Claude drafted units for "Rx pricing disclaimer" and "SOA steps" | failed 2 of 3 | wrong recommendation (AI recommends; a human would reject) | The E-20 test ran on a clean gap log | Before drafting, drop questions an approved unit now answers, and route "answered in another knowledge base" to the admin as an access question (brief p. 12: granting access is human only) |
| **F14** A short keyword query is over-answered (**fixed**) | "mail order pricing" served the pricing disclaimer in 1 of 3 runs (2 of 5 in a probe) | 2 of 3 passed | F1 (answers when nothing answers) | In the baseline, the extra approved unit (line 3, "drug prices can change before they fill") is still waiting for Legal, so it isn't a candidate | Tighten the evidence prompt's keyword rule: a keyword names one subject; a qualifier the units don't cover (mail order) means none |

Also seen in a probe, not in the three runs: "Rx pricing disclaimer" composed the disclaimer with line 3 in 2 of 5 searches
(S06 passed 3 of 3 runs). Same cause as F14: line 3 is approved in the scenario and pending in the baseline.

**Fixes and before/after (same scenario, 3 runs each; same search set, 3 runs each):**
- **F12 fixed:** the evidence checker now gets the question with plan terms spelled out ("SOA" → "scope of appointment"), from the same synonym list retrieval uses (`search.question_text`). S07 "insurance advocate gets the SOA unit": **0 of 3 → 3 of 3**. Regression test: `test_f12_plan_terms_reach_the_evidence_check`.
- **F13 fixed:** before anything is drafted, every logged question is sorted (`gaps.triage`): *answered now* (no draft), *answered in another knowledge base* (an access question to the admin, since granting access is human only), or *content gap* (clustered, drafted). New S08 checks, passing **3 of 3**: no draft for an already-answered question; out-of-scope questions go to the admin. Regression test: `test_f13_gap_triage_only_drafts_real_gaps`.
- **Scenario:** 47, 44, 44 of 48 → **50, 50, 47 of 50** (2 checks added for F13). The one remaining miss (S08, 1 of 3 runs) is F14: "mail order pricing" was answered, so only two of the three questions reached the gap queue.
- **Search set, unchanged:** search log 20/20, golden 8/8, zero-tolerance checks pass, wrong refusals 0/18, wrong answers 0/10 (before and after).
- **F14 fixed (2026-12-19):** the evidence prompt's keyword rule now says every word counts: a qualifier the units don't cover (a channel, delivery method, product, plan or place) means none, and a general unit is not an answer to a narrower search. A prompt change, not a scoring change, so ranking is untouched. Probe in the scenario state (line 3 approved): "mail order pricing" answered **2 of 5 → 0 of 6**, while "Rx pricing disclaimer", "pricing disclaimer", "drug prices", "closing line" and Leo's "SOA" still answer. Regression test: `test_f14_keyword_with_uncovered_qualifier_is_not_answered`.
- **Scenario after F14:** 54, 54, 51 of 54 → **54, 54, 54 of 54** (run scenario-20261219T213036). Search set unchanged: 20/20, 8/8, zero tolerance pass, wrong refusals 0/18, wrong answers 0/10 (run 20261219-212913).
- **Open:** F11 only (it changes scoring for every question; kept as a presentation example of what the eval set missed).

**Lesson:** a fixed baseline hides failures that appear once the AI writes the titles and a different set of units is
approved. The scenario run is now part of the evals, reported in ranges across runs like the search set.


---

## First draft (from traces and build history, before trace labelling)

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
