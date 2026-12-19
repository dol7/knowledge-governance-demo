# Labels

**All labels here are illustrative.** The data is made up, and the labels were drafted by Claude for the demo; the owner reviews them. Each row's `label_source` says so. In production, labels come from Knowledge Ops, and Compliance checks every legal or verbatim item (two-person rule, PRD 3.5).

## `trace_labels.csv`: trace review (56 rows)

**What's in it:** the 28 eval questions, run twice on the same questions:
- **before:** evidence check off (`KH_DEMO_DISABLE_EVIDENCE_CHECK=true`), a search that only uses retrieval scores;
- **after:** evidence check on (the shipped default).

`python -m evals.export_trace_sheet` regenerates the trace columns. The label columns stay for a person to fill in.

**Label columns:**

| Column | What goes in it |
|---|---|
| `note` | What happened, in plain words, written before choosing a category |
| `pass_fail` | PASS if an advocate could rely on the result as served; otherwise FAIL |
| `category` | The failure category (F-codes in `evals/failure_taxonomy.md`); `none` for a clean pass; `F8 partial evidence (watch)` for a pass worth watching |

**Labelling rules:**
- A **decline** passes when no in-scope unit answers the question.
- **Answering anyway** when nothing in scope answers is a FAIL (F1), even if the served text is approved.

## `grounding_labels.csv`: grounding judge set (30 items)

**What it's for:** validating the binary grounding judges by true positive rate (TPR) and true negative rate (TNR), not by agreement.

**Splits:**
- **dev (15):** used to revise a judge prompt. It includes the 10 earlier items, which the judge has already seen.
- **test (15):** held out. These were written before any judge saw them and are used only to report.

**Label rules:**
- **PASS:** every sentence is stated in the cited units or in their approved metadata (type, verbatim).
- **Procedure units** may be paraphrased.
- **Verbatim units** may not: any rewording of verbatim text is a FAIL.
- **Added facts are a FAIL:** advice, numbers, timing or claims not in a unit.
- An intro that only describes the units ("These 2 approved lines must be read word for word:") is a PASS.

**Positive class:** FAIL, the thing we want the judge to catch.
- **TPR** = FAILs the judge catches ÷ all FAIL labels.
- **TNR** = PASSes the judge leaves alone ÷ all PASS labels.
