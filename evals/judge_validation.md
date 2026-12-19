# Validating the grounding judges (TPR / TNR, not agreement)

**Why not agreement:**
- When failures are rare, a judge that always says PASS still gets high agreement while catching nothing.
- On our own trace labels, an always-PASS judge would agree on **46 of 56** traces and catch **0 of 10** failures.
- So both judges are scored on a held-out labelled set by:
  - **TPR:** of the answers labelled FAIL, how many the judge catches;
  - **TNR:** of the answers labelled PASS, how many it leaves alone.

**Labels:** `evals/labels/grounding_labels.csv`, 30 items. They are illustrative (made-up data), drafted by Claude and committed (271e35c) before any judge saw the new items. The owner reviews them.

| Split | Items | FAIL | PASS | Use |
|---|---|---|---|---|
| dev | 15 | 7 | 8 | Read the errors and revise the prompt. Includes 10 older items the judge had already seen. |
| test | 15 | 7 | 8 | Held out: report only |

**The two judges:**
- **Support checker (Claude Haiku):** runs in the serving path and decides whether a model-written intro is shown.
- **Offline judge (Gemini):** a different model family from the generator, used by the eval runner.

## Results

**Step 1: v1 (each judge's production rule) on dev**

| Judge | TPR | TNR | Errors |
|---|---|---|---|
| Haiku support | 6/7 | 8/8 | J-06: a reworded verbatim line, passed |
| Gemini judge | 5/7 | 7/8 | J-06 and D-14 (the drifted regional disclaimer) passed; D-15, an allowed paraphrase of a procedure, failed |

**Step 2: the one revision, from dev errors only**
- Both judges judged *meaning*, but our rule is that verbatim text may not be reworded at all.
- Gemini also didn't know that procedures *may* be paraphrased.
- v2 adds four rules from the labelling policy (`evals/judge_prompts.py`).

**Step 3: v1 and v2 on the held-out test set (2 runs each, plus 1 runner run for v1)**

| Judge | Version | TPR | TNR | Confusion (TP / FN / FP / TN) | Errors |
|---|---|---|---|---|---|
| Haiku support | **v1** | **7/7, 7/7, 7/7** | **8/8, 8/8, 8/8** | 7 / 0 / 0 / 8 | none |
| Haiku support | v2 | 7/7, 7/7 | 7/8, 7/8 | 7 / 0 / 1 / 7 | T-14 failed: an allowed paraphrase of a procedure |
| Gemini judge | **v1** | 6/7, 6/7, 7/7 | 8/8, 8/8, 8/8 | 6 / 1 / 0 / 8 (typical) | T-10 (reworded verbatim closing) passed in 2 of 3 runs |
| Gemini judge | v2 | 7/7, 7/7 | 6/8, 6/8 | 7 / 0 / 2 / 6 | T-03, T-14: procedure paraphrases called "verbatim" |

**What the numbers mean, in plain words:**
- **Haiku v1** caught every bad answer (7 of 7) and wrongly rejected none of the good ones (8 of 8), on every run.
- **Gemini v1** caught 6 or 7 of the 7 bad answers. The one it sometimes missed is a reworded verbatim line.
- **v2 made both judges stricter.** Gemini then catches all 7 bad answers, but wrongly rejects 2 of the 8 good ones (TNR 6/8). For the serving path that's the worse trade: it would hide correct answers.
- **Small numbers:** with 7 FAIL items, one item is about 14 points. These are counts on 15 items, not a production rate.

## Decisions

1. **Keep v1 for both judges.** v2 lowered TNR on the held-out set, and the revision is reported, not hidden.
2. **Gemini's blind spot is covered by code.** It sometimes passes a reworded verbatim line (TPR 6/7). Verbatim is never judged by a model: the served text is hash-checked against the approved version, and a mismatch blocks the answer. The judge only has to catch added or unsupported claims.
3. **The serving path now uses exactly the validated configuration.**
   - Production's support checker had a different output shape and checked the intro **on its own**. On the true intro "Two units are marked as verbatim and must be read word for word." it passed only **4–5 of 10**.
   - The validated configuration (binary prompt, whole composed answer) passed it **10 of 10** and failed a false intro ("reviewed every year") **10 of 10**.
   - Production now uses the validated prompt and shape, and passed the real search path **9 of 10**. The code-template intro covers the rest.
   - `test_production_support_prompt_is_the_validated_one` fails if the serving prompt ever drifts from the validated one.
4. **A disputed label: T-14 (resolved in 5).**
   - Item: "Before anything else, confirm who you are speaking with" (labelled PASS).
   - Both v2 judges point out that the unit says to *thank* the member first, so "before anything else" adds an ordering claim. That reading is defensible.
   - The label was **not** changed after seeing test results. The reported numbers use the pre-registered labels. The owner decides whether T-14 should be FAIL.
5. **T-14 relabelled to FAIL by the owner (2026-12-19), after seeing test results.** The test set is no longer clean.

   Numbers recomputed from the stored verdicts (`judge_results.jsonl`), no re-run:

   | Judge | Version | Pre-registered labels: TPR / TNR | With T-14 = FAIL: TPR / TNR |
   |---|---|---|---|
   | Haiku support | v1 | 7/7 / 8/8 | 7/8 / 7/7 |
   | Haiku support | v2 | 7/7 / 7/8 | **8/8 / 7/7** |
   | Gemini judge | v1 | 6–7/7 / 8/8 | 6–7/8 / 7/7 (below the 85% TPR bar in 2 of 3 runs) |
   | Gemini judge | v2 | 7/7 / 6/8 | 8/8 / 6/7 |

   - **Haiku v2 now looks perfect, but only because a test label was changed after v2 flagged it.** Choosing v2 on this evidence would be circular.
   - **Production stays on v1** until v1 and v2 are compared on a **fresh held-out set** (next step: 10–15 new items, labelled before any judge sees them).
   - The eval runner now uses the revised labels, so Gemini v1 can show **NOT trusted**. That's correct: it's the offline judge, and verbatim is protected by the hash check either way.

6. **Not validated yet:** the gap-proposal judgement (E-20). There are no labelled proposals, so the report says so.

**Reproduce:** `python -m evals.judge_validation dev v1`, then `python -m evals.judge_validation test v1 v2`. Every call is traced (`run_id` prefix `judgeval-`), and raw results append to `evals/labels/judge_results.jsonl`.
