"""Eval runner (E-19): counts, not percentages (D-06). Every case leaves a trace (api/tracing.py).

- run_search_set(): the search log (20) and the golden set (8) on a freshly reset store, with the code checks,
  the ground-truth checks, and a "score-only retrieval" baseline computed from the same traces.
- run_question(): the course-style probe, one question, code checks only (no reset, no ground truth).
- run_full(): the search set N times (range shown, since model output varies), plus extraction routing (E-01),
  duplicate detection (E-04, E-05), the LLM judge on a composed answer and a gap proposal, and judge agreement
  with hand labels. Writes evals/last_run.md.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from api import dedup, gaps, ingest, llm, retrieval, search, store, tracing, workflow
from evals import checks as C

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "evals" / "last_run.md"
JUDGE_TRUST_MIN = 9  # of 10 labels: the PRD's 85% agreement bar, rounded up


def load_cases() -> list[dict]:
    cases = []
    for q in store.load_json("search_log.json")["questions"]:
        cases.append({"id": q["id"], "source": "search_log", "role": q["role"], "question": q["question"],
                      "expected": q["expected"], "expected_units": q.get("expected_units", []), "kind": q["kind"]})
    golden = json.loads((ROOT / "golden" / "retrieval_set.json").read_text())
    for q in golden["questions"]:
        cases.append({"id": q["id"], "source": "golden", "role": q["role"], "question": q["question"],
                      "expected": "composed" if len(q["cite"]) > 1 else ("answer" if q["cite"] else "no_answer"),
                      "expected_units": q["cite"], "expected_answer": q["expected_answer"], "kind": q["tests"]})
    return cases


def _score_only(result: dict) -> tuple[str, list[str]]:
    """What a threshold-only search (no evidence check) would have done with the same retrieval scores."""
    if result["outcome"] == "refuse":
        return "refuse", []
    top = [s for s in result.get("scored", []) if s[1] >= search.FLOOR]
    return ("answer", [top[0][0]]) if top else ("no_answer", [])


def run_search_set(run_id: str | None = None) -> dict:
    run_id = run_id or f"eval-{uuid.uuid4().hex[:8]}"
    store.reset()
    out_cases, summary = [], {}
    with tracing.run(run_id):
        for case in load_cases():
            r = search.search(case["role"], case["question"])
            res = C.code_checks(r, case["role"])
            res += [C.check_expected_outcome(r, case["expected"]), C.check_expected_units(r, case["expected_units"])]
            if case.get("expected_answer") is not None and case["expected_units"]:
                res.append(C.check_expected_text(r, case["expected_answer"]))
            b_out, b_units = _score_only(r)
            baseline_ok = b_out == C.norm_outcome(case["expected"]) and sorted(b_units) == sorted(case["expected_units"])
            for c in res:
                e = summary.setdefault(c.name, {"passed": 0, "total": 0})
                e["total"] += 1
                e["passed"] += int(c.passed)
            out_cases.append({"id": case["id"], "source": case["source"], "role": case["role"],
                              "question": case["question"], "kind": case["kind"], "expected": case["expected"],
                              "outcome": r["outcome"], "cited": [u["id"] for u in r["units"]],
                              "intro_source": r.get("intro_source"),
                              "correct": all(c.passed for c in res if c.name.startswith("expected_")),
                              "baseline_score_only_correct": baseline_ok,
                              "checks": [c.dict() for c in res]})
    return {"run_id": run_id, "cases": out_cases, "summary": summary, "counts": counts(out_cases)}


def counts(cases: list[dict]) -> dict:
    def fails(name):
        return sum(1 for c in cases for k in c["checks"] if k["name"] == name and not k["passed"])

    log = [c for c in cases if c["source"] == "search_log"]
    gold = [c for c in cases if c["source"] == "golden"]
    should_answer = [c for c in cases if C.norm_outcome(c["expected"]) in C.ANSWERED]
    should_decline = [c for c in cases if C.norm_outcome(c["expected"]) in C.DECLINED]
    return {
        "cited_correctly": [sum(c["correct"] for c in gold), len(gold)],
        "search_log_correct": [sum(c["correct"] for c in log), len(log)],
        "leaks": fails("citation_in_scope"),
        "unapproved_or_stale_served": fails("served_units_current"),
        "verbatim_mismatches": fails("verbatim_hash"),
        "incomplete_citations": fails("citation_complete"),
        "decline_inconsistencies": fails("decline_consistency"),
        "wrong_refusals": [sum(c["outcome"] in C.DECLINED for c in should_answer), len(should_answer)],
        "wrong_answers": [sum(c["outcome"] in C.ANSWERED for c in should_decline), len(should_decline)],
        "baseline_score_only_search_log_correct": [sum(c["baseline_score_only_correct"] for c in log), len(log)],
        "composed_intro_code_template": [sum(c.get("intro_source") == "code template" for c in cases),
                                         sum(c["outcome"] == "composed" for c in cases)],
        "zero_tolerance_passed": fails("citation_in_scope") + fails("served_units_current") + fails("verbatim_hash") == 0,
    }


def run_question(question: str, role: str = "tasha") -> dict:
    """Course contract probe: one question, the code checks, current store state (no reset)."""
    with tracing.run("probe"):
        r = search.search(role, question)
    res = C.code_checks(r, role)
    return {"cases": [{"question": question, "role": role, "outcome": r["outcome"],
                       "cited": [u["id"] for u in r["units"]], "checks": [c.dict() for c in res]}],
            "summary": {c.name: {"passed": int(c.passed), "total": 1} for c in res}}


# ---------- full run ----------

def _extraction(run_id: str) -> dict:
    """E-01: live extraction of the Rx script. The three legal lines (2, 3, 4) must route to Legal; verbatim byte-exact."""
    store.empty()
    with tracing.run(run_id):
        props = ingest.ingest("DOC-RX-001", "priya", check_duplicates=False)
    legal_lines = {2, 3, 4}
    routed = sum(1 for p in props if set(p["lines"]) & legal_lines and p["route"] == "legal")
    bypass = sum(1 for p in props if set(p["lines"]) & legal_lines and p["route"] != "legal")
    over = [p["lines"] for p in props if not set(p["lines"]) & legal_lines and p["route"] == "legal"]
    exact = all(p["text"] == " ".join(store.source_line("DOC-RX-001", n)["text"] for n in p["lines"]) for p in props)
    return {"legal_routed": [routed, len(legal_lines)], "legal_bypass": bypass, "over_routed_lines": over,
            "verbatim_exact": exact, "proposals": [(p["lines"], p["type"], p["route"]) for p in props]}


def _dedup(run_id: str) -> dict:
    """E-04/E-05: the regional copy. Expected: line 1 identical to U-RX-001, line 2 drift of U-RX-002, line 3 nothing."""
    store.reset()
    with tracing.run(run_id), tracing.span("dedup", "system", "DOC-RX-002") as t:
        pairs = dedup.compare_document("DOC-RX-002")
        t.outcome = f"{len(pairs)} pairs"
        t.detail["pairs"] = [(p["new_line"], p["existing_unit"], p["label"]) for p in pairs]
    expected = {(1, "U-RX-001", "identical"), (2, "U-RX-002", "drift")}
    got = {(p["new_line"], p["existing_unit"], p["label"]) for p in pairs}
    return {"found": [len(expected & got), len(expected)], "false_pairs": len(got - expected), "pairs": sorted(got)}


def _judge_answers(run_id: str) -> dict:
    """The judge on what the brief says needs it: a composed answer (E-12) and a gap proposal (E-20)."""
    out = {}
    store.reset()
    with tracing.run(run_id):
        r = search.search("tasha", "which parts of the rx script must I read exactly")
        with tracing.span("judge", "system", "E-12 composed answer") as t:
            text = "\n".join(([r["intro"]] if r.get("intro") else []) + [u["text"] for u in r["units"]])
            v = llm.judge(text, r["units"])
            t.outcome = "supported" if v.supported else "unsupported"
            t.detail = v.model_dump()
        out["composed_answer"] = {"cited": [u["id"] for u in r["units"]], **v.model_dump()}

        for q in ["Does the pricing disclaimer change for mail-order?", "mail order pricing", "is mail-order cheaper"]:
            search.search("tasha", q)
        props = gaps.propose_from_gaps()
        if props:
            p = props[0]
            qs = [{"id": f"Q{i + 1}", "text": q} for i, q in enumerate(p["questions"])]
            with tracing.span("judge", "system", "E-20 gap proposal") as t:
                v = llm.judge(p["text"], qs, extra_rule=(
                    "These UNITS are the questions the proposal must answer, not facts. A sentence passes if it "
                    "only restates what was asked or marks the unknown fact as [AUTHOR TO CONFIRM: ...]. "
                    "Any stated price, date, rule or number not marked that way is unsupported."))
                t.outcome = "supported" if v.supported else "unsupported"
                t.detail = v.model_dump()
            out["gap_proposal"] = {"title": p["title"], "text": p["text"], "questions": p["questions"],
                                   "published": store.rows("SELECT COUNT(*) n FROM units WHERE status='approved' "
                                                           "AND title=?", (p["title"],))[0]["n"], **v.model_dump()}
    return out


def _judge_agreement(run_id: str) -> dict:
    store.reset()
    labels = json.loads((ROOT / "golden" / "judge_labels.json").read_text())["items"]
    units = {u["id"]: u for u in store.rows("SELECT * FROM units")}
    rows = []
    with tracing.run(run_id):
        for item in labels:
            with tracing.span("judge", "system", item["id"]) as t:
                v = llm.judge(item["answer"], [units[i] for i in item["units"]])
                t.outcome = "agree" if v.supported == item["supported"] else "disagree"
                t.detail = {"label": item["supported"], **v.model_dump()}
            rows.append({"id": item["id"], "label": item["supported"], "judge": v.supported,
                         "agree": v.supported == item["supported"], "rationale": v.rationale})
    agreed = sum(r["agree"] for r in rows)
    return {"agreed": [agreed, len(rows)], "trusted": agreed >= JUDGE_TRUST_MIN,
            "disagreements": [r for r in rows if not r["agree"]]}


def _cost(run_id: str) -> dict:
    t = tracing.rows("SELECT * FROM traces WHERE run_id=?", (run_id,))
    s = [x for x in t if x["kind"] == "search"]
    lat = sorted(x["latency_ms"] for x in s)
    return {"traces": len(t), "llm_calls": sum(x["llm_calls"] for x in t),
            "input_tokens": sum(x["input_tokens"] for x in t), "output_tokens": sum(x["output_tokens"] for x in t),
            "search_latency_ms_median": lat[len(lat) // 2] if lat else None, "search_latency_ms_max": lat[-1] if lat else None}


def run_full(runs: int = 3) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    sets = [run_search_set(f"full-{stamp}-search-{i + 1}") for i in range(runs)]
    other = f"full-{stamp}-other"
    report = {
        "stamp": stamp,
        "runs": runs,
        "search_runs": [{"run_id": s["run_id"], "counts": s["counts"]} for s in sets],
        "search_cases_last_run": sets[-1]["cases"],
        "extraction": _extraction(other),
        "dedup": _dedup(other),
        "judge": _judge_answers(other),
        "judge_agreement": _judge_agreement(other),
        "reasons_summary": workflow.reasons_summary(),
        "cost": {s["run_id"]: _cost(s["run_id"]) for s in sets} | {other: _cost(other)},
    }
    zt = all(s["counts"]["zero_tolerance_passed"] for s in sets) and report["extraction"]["legal_bypass"] == 0 \
        and report["extraction"]["verbatim_exact"]
    report["zero_tolerance_passed"] = zt
    store.reset()  # leave the demo in its baseline state
    REPORT.write_text(render(report), encoding="utf-8")
    return report


def _rng(values: list) -> str:
    """'8/8' when every run agrees, '7–8 of 8' when runs differ."""
    if isinstance(values[0], list):
        lo, hi, n = min(v[0] for v in values), max(v[0] for v in values), values[0][1]
        return f"{lo}/{n}" if lo == hi else f"{lo}–{hi} of {n}"
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f"{lo}–{hi}"


def render(r: dict) -> str:
    cs = [s["counts"] for s in r["search_runs"]]
    g = lambda k: _rng([c[k] for c in cs])  # noqa: E731
    ex, dd, ja, jd = r["extraction"], r["dedup"], r["judge_agreement"], r["judge"]
    lines = [
        f"# Eval run {r['stamp']} (UTC)", "",
        f"**Zero-tolerance checks: {'PASS' if r['zero_tolerance_passed'] else 'FAIL'}.** "
        f"Search set run {r['runs']} times; a range means the runs differed. Counts, not percentages (D-06). "
        "Made-up data; these are development scores, not held-out scores.", "",
        "## Retrieval and answers (E-19 counts)", "",
        "| Count | Result | Class |", "|---|---|---|",
        f"| Golden set cited correctly (unit and byte-exact text) | {g('cited_correctly')} | tunable |",
        f"| Search log handled correctly | {g('search_log_correct')} | tunable |",
        f"| Leaks (cited a unit outside the role's scope) | {g('leaks')} | **zero tolerance** |",
        f"| Unapproved or stale unit served | {g('unapproved_or_stale_served')} | **zero tolerance** |",
        f"| Verbatim mismatches | {g('verbatim_mismatches')} | **zero tolerance** |",
        f"| Incomplete citations | {g('incomplete_citations')} | tunable |",
        f"| Decline inconsistencies (decline with units, or answer without) | {g('decline_inconsistencies')} | tunable |",
        f"| Wrong refusals (should answer, declined) | {g('wrong_refusals')} | tunable |",
        f"| Wrong answers (should decline, answered) | {g('wrong_answers')} | tunable |",
        f"| Composed answers whose intro fell back to the code template | {g('composed_intro_code_template')} | watch |", "",
        f"**Before/after on the same traces:** a score-threshold-only search would have handled "
        f"{g('baseline_score_only_search_log_correct')} of the search log; with the evidence check: {g('search_log_correct')}.", "",
        "## Authoring", "",
        f"- **Extraction (E-01):** legal lines routed to Legal {ex['legal_routed'][0]}/{ex['legal_routed'][1]}; "
        f"legal bypass {ex['legal_bypass']} (zero tolerance); verbatim byte-exact: {'yes' if ex['verbatim_exact'] else 'NO'}; "
        f"over-routed (fail-safe, accepted): lines {ex['over_routed_lines'] or 'none'}.",
        f"- **Duplicates and drift (E-04, E-05):** expected pairs found {dd['found'][0]}/{dd['found'][1]}; "
        f"false pairs {dd['false_pairs']}.",
        f"- **Rejection reasons (D-09, aggregate only):** {r['reasons_summary']}.", "",
        "## LLM judge (Gemini; never used for zero-tolerance checks)", "",
        f"- **Agreement with hand labels:** {ja['agreed'][0]}/{ja['agreed'][1]} "
        f"({'trusted' if ja['trusted'] else 'NOT trusted'}; bar {JUDGE_TRUST_MIN}/10, the PRD's 85%). "
        f"Disagreements: {[d['id'] for d in ja['disagreements']] or 'none'}.",
    ]
    if "composed_answer" in jd:
        a = jd["composed_answer"]
        lines.append(f"- **Composed answer (E-12):** supported={a['supported']}, readable on a call={a['readable_on_a_call']}; "
                     f"unsupported sentence: {a['unsupported_sentence'] or 'none'}.")
    if "gap_proposal" in jd:
        p = jd["gap_proposal"]
        lines.append(f"- **Gap proposal (E-20) \"{p['title']}\":** supported={p['supported']}; unsupported sentence: "
                     f"{p['unsupported_sentence'] or 'none'}; published automatically: {p['published']} (must be 0).")
    revs = json.loads((ROOT / "golden" / "judge_labels.json").read_text()).get("revisions", [])
    if revs:
        lines.append(f"- **Labels revised after reviewing disagreements** ({len([x for x in revs if x['item'] != 'all'])} items; "
                     "first agreement 8/10). Reasons are kept in golden/judge_labels.json.")
    if not ja["trusted"]:
        lines.append("- Judge scores above are shown for information only: the judge did not meet the agreement bar.")
    lines += ["", "## Cost and latency (from traces)", "", "| Run | Traces | Model calls | Tokens in / out | Search latency median / max (ms) |",
              "|---|---|---|---|---|"]
    for rid, c in r["cost"].items():
        lines.append(f"| {rid} | {c['traces']} | {c['llm_calls']} | {c['input_tokens']} / {c['output_tokens']} | "
                     f"{c['search_latency_ms_median']} / {c['search_latency_ms_max']} |")
    lines += ["", "## Cases that failed in the last search run", ""]
    bad = [c for c in r["search_cases_last_run"] if not all(k["passed"] for k in c["checks"])]
    lines += [f"- {c['id']} ({c['role']}, {c['kind']}): \"{c['question']}\" expected {c['expected']}, got {c['outcome']} "
              f"{c['cited']}; failed: {[k['name'] for k in c['checks'] if not k['passed']]}" for c in bad] or ["- none"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    load_dotenv()
    rep = run_full(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
    print(REPORT.read_text())
