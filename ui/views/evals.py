"""Evals: counts (not percentages), the labelled failure taxonomy, judge validation by TPR/TNR, and traces."""
import streamlit as st

from client import ApiError, act, get, post, safe

st.title("Evals")
st.caption("Counts, not percentages. Zero-tolerance checks must be 0 every run. Judges are trusted only by "
           "TPR and TNR on a held-out labelled set, with FAIL as the class to catch. Labels are illustrative "
           "(made-up data, drafted by Claude, for the owner to review).")

tabs = st.tabs(["Scenario", "Search set", "Failure taxonomy", "Judge validation", "Full run report", "Traces"])

with tabs[0]:
    st.markdown("The brief's scenario run end to end from scratch, with every check counted per run "
                "(the Scenario page walks it step by step).")
    try:
        st.markdown(get("/scenario/report"))
    except ApiError:
        st.caption("No scenario run yet: run it on the Scenario page, or POST /scenario/run?runs=3.")


with tabs[1]:
    st.markdown("The built-in set: 20 questions from the made-up search log and 8 golden questions with expected "
                "answers. Runs on a reset store with live models (a few cents, a minute or two).")
    if st.button("Run the search set", type="primary"):
        with st.spinner("Running 28 searches..."):
            res = act("", post, "/eval", {}, timeout=600)
        if res:
            st.session_state["eval_res"] = res
    res = st.session_state.get("eval_res")
    if res:
        st.subheader("Checks")
        st.dataframe([{"check": k, "passed": v["passed"], "total": v["total"], "failed": v["total"] - v["passed"]}
                      for k, v in res["summary"].items()], hide_index=True, width="stretch")
        if res.get("counts"):
            st.subheader("Counts")
            st.json(res["counts"])
        st.subheader("Cases")
        st.dataframe([{"id": c.get("id"), "role": c["role"], "question": c["question"], "expected": c.get("expected"),
                       "outcome": c["outcome"], "cited": ", ".join(c["cited"]), "correct": c.get("correct"),
                       "failed checks": ", ".join(k["name"] for k in c["checks"] if not k["passed"])}
                      for c in res["cases"]], hide_index=True, width="stretch")

with tabs[2]:
    st.markdown("56 labelled traces: the same 28 questions before (score-only search) and after the fix "
                "(evidence check). Each has a note, PASS or FAIL, and a failure category.")
    st.code(safe(get, "/eval/taxonomy", default="not available"), language=None)
    labels = safe(get, "/eval/trace-labels", default=[])
    arm = st.radio("Arm", ["before", "after"], horizontal=True)
    only_fail = st.checkbox("Failures only")
    st.dataframe([{k: r[k] for k in ("case_id", "role", "question", "expected", "outcome", "cited_units",
                                     "pass_fail", "category", "note")}
                  for r in labels if r["arm"].startswith(arm) and (not only_fail or r["pass_fail"] == "FAIL")],
                 hide_index=True, width="stretch")

with tabs[3]:
    st.markdown("Two binary grounding judges on 30 labelled items (15 dev, 15 held-out test). Bar to trust a "
                "judge: **TPR and TNR at least 85% each**. Agreement alone is a trap: an always-PASS judge agrees "
                "on most items and catches nothing.")
    runs = safe(get, "/eval/judges", default=[])
    if runs:
        labelset = st.radio("Labels", ["current", "at_run"], horizontal=True,
                            format_func={"current": "Current labels (T-14 relabelled FAIL, post-hoc)",
                                         "at_run": "Labels when the judge ran (pre-registered)"}.get)
        table = []
        for i, r in enumerate(runs):
            m = r[labelset]
            tpr, tnr = m["TPR"], m["TNR"]
            ok = tpr[1] and tnr[1] and tpr[0] / tpr[1] >= 0.85 and tnr[0] / tnr[1] >= 0.85
            table.append({"#": i, "split": r["split"], "judge": r["judge"], "prompt": r["version"],
                          "repeat": r["repeat"], "TPR": f"{tpr[0]}/{tpr[1]}", "TNR": f"{tnr[0]}/{tnr[1]}",
                          "agreement": f"{m['agreement'][0]}/{m['agreement'][1]}", "meets bar": bool(ok),
                          "relabelled since run": ", ".join(r["relabelled"])})
        st.dataframe(table, hide_index=True, width="stretch")
        pick = st.selectbox("Confusion matrix for run", [t["#"] for t in table],
                            format_func=lambda i: f"{table[i]['split']} · {table[i]['judge']} · {table[i]['prompt']}"
                                                  f" · repeat {table[i]['repeat']}")
        m = runs[pick][labelset]
        st.table({"": ["Label FAIL", "Label PASS"], "Judge FAIL": [m["TP"], m["FP"]], "Judge PASS": [m["FN"], m["TN"]]})
        for e in runs[pick]["errors"]:
            st.caption(f"{e['item_id']} ({e['case_type']}): label {e['label']}, judge {e['judge']}: {e['reason']}")
        st.info("Production keeps prompt v1 for the serving-path support check until a fresh held-out set is "
                "labelled: the T-14 relabel was made after seeing results, so it cannot decide between v1 and v2.")
    else:
        st.caption("No judge runs recorded.")

with tabs[4]:
    try:
        st.code(get("/eval/report"), language=None)
    except ApiError:
        st.caption("No full run yet. A full run (search set x runs, extraction routing, duplicates, judges, cost) "
                   "is started with POST /eval/full from the API docs.")

with tabs[5]:
    kind = st.selectbox("Kind", ["", "search", "ingest", "judge"])
    traces = safe(get, f"/traces?limit=200{'&kind=' + kind if kind else ''}", default=[])
    st.dataframe([{k: t[k] for k in ("id", "ts", "run_id", "kind", "actor", "input", "outcome", "cited",
                                     "latency_ms", "llm_calls", "input_tokens", "output_tokens", "error")}
                  for t in traces], hide_index=True, width="stretch")
    if traces:
        tid = st.selectbox("Trace detail", [t["id"] for t in traces])
        t = next(t for t in traces if t["id"] == tid)
        st.json({"detail": t["detail"], "calls": t["calls"]})
