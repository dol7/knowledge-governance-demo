"""Validate binary grounding judges by TPR / TNR on a held-out set (not raw agreement).

Two judges, same labels (evals/labels/grounding_labels.csv):
- support checker: Claude Haiku, runs in the serving path (decides whether a composed intro is shown);
- offline judge: Gemini, a different model family from the generator, used by the eval runner.

Positive class = FAIL (the thing a judge must catch).
  TPR = judge FAIL on items labelled FAIL / items labelled FAIL     (catches the bad ones)
  TNR = judge PASS on items labelled PASS / items labelled PASS     (leaves the good ones alone)

Protocol: v1 = each judge's production rule. Run v1 on dev only, read its errors, write v2 from dev only,
then run v1 and v2 on the held-out test set (twice each, to show run-to-run variance).

    python -m evals.judge_validation dev v1          # step 1: dev only
    python -m evals.judge_validation test v1 v2      # step 3: held-out test, after v2 is written
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from api import llm, store, tracing
from evals.judge_prompts import PROMPTS

ROOT = Path(__file__).resolve().parent
LABELS = ROOT / "labels" / "grounding_labels.csv"
RESULTS = ROOT / "labels" / "judge_results.jsonl"


class BinaryVerdict(BaseModel):
    verdict: Literal["PASS", "FAIL"]
    reason: str


def _units_block(ids: list[str], units: dict) -> str:
    return "\n".join(f"[{i}] (approved metadata: type {units[i]['type']}"
                     f"{'; verbatim, must be read word for word' if units[i]['verbatim'] else ''}) {units[i]['text']}"
                     for i in ids)


def ask(judge: str, version: str, units_block: str, answer: str) -> BinaryVerdict:
    prompt = PROMPTS[judge][version]
    user = f"UNITS:\n{units_block}\n\nANSWER:\n{answer}"
    if judge == "haiku_support":
        return llm.claude_parse(llm.CLASSIFY_MODEL, prompt, user, BinaryVerdict)
    t0 = time.perf_counter()
    res = llm.gemini().models.generate_content(
        model=llm.GEMINI_JUDGE_MODEL, contents=f"{prompt}\n\n{user}",
        config={"response_mime_type": "application/json", "response_schema": BinaryVerdict})
    um = getattr(res, "usage_metadata", None)
    tracing.record_call("BinaryVerdict", llm.GEMINI_JUDGE_MODEL, int((time.perf_counter() - t0) * 1000),
                        getattr(um, "prompt_token_count", 0) or 0, getattr(um, "candidates_token_count", 0) or 0)
    return res.parsed if isinstance(res.parsed, BinaryVerdict) else BinaryVerdict.model_validate_json(res.text)


def load(split: str) -> list[dict]:
    return [r for r in csv.DictReader(LABELS.open(encoding="utf-8")) if r["split"] == split]


def matrix(rows: list[dict]) -> dict:
    tp = sum(r["label"] == "FAIL" and r["judge"] == "FAIL" for r in rows)
    fn = sum(r["label"] == "FAIL" and r["judge"] == "PASS" for r in rows)
    tn = sum(r["label"] == "PASS" and r["judge"] == "PASS" for r in rows)
    fp = sum(r["label"] == "PASS" and r["judge"] == "FAIL" for r in rows)
    return {"TP": tp, "FN": fn, "TN": tn, "FP": fp, "TPR": [tp, tp + fn], "TNR": [tn, tn + fp],
            "agreement": [tp + tn, len(rows)]}


def run(split: str, judge: str, version: str, repeat: int) -> dict:
    store.reset()
    units = {u["id"]: u for u in store.rows("SELECT * FROM units")}
    rows = []
    with tracing.run(f"judgeval-{split}-{judge}-{version}-r{repeat}"):
        for it in load(split):
            with tracing.span("judge", "system", it["item_id"]) as t:
                v = ask(judge, version, _units_block(it["units"].split(), units), it["answer"])
                t.outcome = v.verdict
                t.detail = {"label": it["label"], "reason": v.reason, "judge": judge, "version": version}
            rows.append({"item_id": it["item_id"], "case_type": it["case_type"], "label": it["label"],
                         "judge": v.verdict, "reason": v.reason})
    out = {"split": split, "judge": judge, "version": version, "repeat": repeat, **matrix(rows),
           "errors": [r for r in rows if r["label"] != r["judge"]], "rows": rows}
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(out) + "\n")
    return out


def show(o: dict) -> None:
    print(f"\n== {o['split']} | {o['judge']} | {o['version']} | run {o['repeat']}")
    print(f"   TPR {o['TPR'][0]}/{o['TPR'][1]}  TNR {o['TNR'][0]}/{o['TNR'][1]}  (agreement {o['agreement'][0]}/{o['agreement'][1]})")
    print(f"   confusion: TP {o['TP']}  FN {o['FN']}  FP {o['FP']}  TN {o['TN']}")
    for e in o["errors"]:
        print(f"   x {e['item_id']} [{e['case_type']}] label {e['label']}, judge {e['judge']}: {e['reason']}")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    split, versions = sys.argv[1], sys.argv[2:]
    repeats = 2 if split == "test" else 1
    for judge in ("haiku_support", "gemini_judge"):
        for version in versions:
            for rep in range(1, repeats + 1):
                show(run(split, judge, version, rep))
