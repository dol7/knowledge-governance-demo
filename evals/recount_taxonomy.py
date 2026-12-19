"""Recount the failure taxonomy from the trace labels (evals/labels/trace_labels.csv), and check the
code checks against those labels by TPR / TNR (positive class = FAIL). No model calls.

    python -m evals.recount_taxonomy
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

LABELS = Path(__file__).resolve().parent / "labels" / "trace_labels.csv"
IMPACT = {"F1": 3, "F2": 2, "F3": 3}  # 3 compliance / wrong legal wording, 2 wrong answer on a call, 1 cost
# The taxonomy as first written (before trace-by-trace labelling), for the "compare with the answer key" step.
EARLIER = {"Q-04": "F2", "G-02": "F2", "Q-13": "F2", "Q-12": "F3", "G-05": "F3",
           "Q-15": "F1", "Q-16": "F1", "Q-17": "F1", "Q-18": "F1", "G-07": "F1"}


def norm(expected: str) -> str:
    return {"no_answer_scope": "no_answer"}.get(expected, expected)


def code_check_fail(r: dict, expected_units: dict) -> bool:
    """The ground-truth code checks: expected_outcome and expected_units."""
    got = sorted(r["cited_units"].split())
    return r["outcome"] != norm(r["expected"]) or got != sorted(expected_units[r["case_id"]])


def main() -> str:
    from evals.runner import load_cases
    exp_units = {c["id"]: c["expected_units"] for c in load_cases()}
    rows = list(csv.DictReader(LABELS.open(encoding="utf-8")))
    out = []
    for arm in ("before", "after"):
        a = [r for r in rows if r["arm"].startswith(arm)]
        fails = [r for r in a if r["pass_fail"] == "FAIL"]
        out.append(f"{arm}: {len(a) - len(fails)} PASS / {len(fails)} FAIL")
    cats = Counter(r["category"].split()[0] for r in rows if r["pass_fail"] == "FAIL")
    out.append("\nCategories (from labels, both arms), ranked by frequency x impact:")
    for c, n in sorted(cats.items(), key=lambda kv: -kv[1] * IMPACT[kv[0]]):
        out.append(f"  {c}: {n} x impact {IMPACT[c]} = {n * IMPACT[c]}")
    tp = sum(r["pass_fail"] == "FAIL" and code_check_fail(r, exp_units) for r in rows)
    fn = sum(r["pass_fail"] == "FAIL" and not code_check_fail(r, exp_units) for r in rows)
    tn = sum(r["pass_fail"] == "PASS" and not code_check_fail(r, exp_units) for r in rows)
    fp = sum(r["pass_fail"] == "PASS" and code_check_fail(r, exp_units) for r in rows)
    out.append(f"\nCode checks (expected_outcome + expected_units) vs labels: TPR {tp}/{tp + fn}, TNR {tn}/{tn + fp}"
               f"  (TP {tp} FN {fn} FP {fp} TN {tn})")
    n_fail = sum(r["pass_fail"] == "FAIL" for r in rows)
    out.append(f"Always-PASS judge on the same labels: TPR 0/{n_fail}, TNR {len(rows) - n_fail}/{len(rows) - n_fail}, "
               f"agreement {len(rows) - n_fail}/{len(rows)}  <- the agreement trap")
    diffs = [(r["case_id"], EARLIER[r["case_id"]], r["category"].split()[0]) for r in rows
             if r["arm"].startswith("before") and r["case_id"] in EARLIER and r["category"].split()[0] != EARLIER[r["case_id"]]]
    out.append(f"\nLabels vs the first taxonomy: {len(diffs)} differ: {diffs or 'none'}")
    watch = Counter(r["category"] for r in rows if r["pass_fail"] == "PASS" and r["category"] != "none")
    out.append(f"Passes flagged to watch: {dict(watch)}")
    return "\n".join(out)


if __name__ == "__main__":
    print(main())
