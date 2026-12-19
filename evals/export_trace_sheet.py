"""Export a trace labelling sheet: the 28 eval questions run twice on the same questions,
once with the evidence check OFF ("before", the score-threshold search) and once ON ("after").

    python -m evals.export_trace_sheet            # writes evals/labels/trace_labels.csv (label columns empty)

Label columns (note, pass_fail, category, label_source) are filled by a person, never by this script.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

from api import search, store, tracing
from evals.runner import load_cases

OUT = Path(__file__).resolve().parent / "labels" / "trace_labels.csv"
FIELDS = ["row", "arm", "case_id", "source", "role", "question", "kind", "expected", "outcome", "cited_units",
          "served_text", "intro", "evidence_label", "top_scores", "latency_ms", "llm_calls", "trace_id", "run_id",
          "note", "pass_fail", "category", "label_source"]


def _run(arm: str, run_id: str) -> list[dict]:
    store.reset()
    rows = []
    with tracing.run(run_id):
        for c in load_cases():
            r = search.search(c["role"], c["question"])
            t = tracing.rows("SELECT * FROM traces ORDER BY id DESC LIMIT 1")[0]
            rows.append({
                "arm": arm, "case_id": c["id"], "source": c["source"], "role": c["role"], "question": c["question"],
                "kind": c["kind"], "expected": c["expected"], "outcome": r["outcome"],
                "cited_units": " ".join(u["id"] for u in r["units"]),
                "served_text": " || ".join(u["text"] for u in r["units"]), "intro": r.get("intro", ""),
                "evidence_label": t["detail"].get("evidence_check", r.get("evidence", "")),
                "top_scores": " ".join(f"{i}:{s}" for i, s in (r.get("scored") or [])[:3]),
                "latency_ms": t["latency_ms"], "llm_calls": t["llm_calls"], "trace_id": t["id"], "run_id": run_id,
                "note": "", "pass_fail": "", "category": "", "label_source": ""})
    return rows


def main() -> None:
    os.environ["KH_DEMO_DISABLE_EVIDENCE_CHECK"] = "true"
    before = _run("before (evidence check off)", "label-before")
    os.environ.pop("KH_DEMO_DISABLE_EVIDENCE_CHECK")
    after = _run("after (evidence check on)", "label-after")
    store.reset()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for i, r in enumerate(before + after, 1):
            w.writerow({"row": i, **r})
    print(f"wrote {len(before) + len(after)} rows to {OUT}")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    main()
