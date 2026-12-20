"""The brief's scenario, end to end, as a guided run that is also an eval.

Scenario (made-up): the legal pricing disclaimer lives in three documents with three wordings. The advocate,
the voice bot and the website each use a different one, and when Legal revises it no one can find every copy.
The platform turns this into one approved unit, cited, used by every channel, and revised in one place.

Each step is tagged with its row in the brief's "Where AI decides, recommends, or hands off" table:
  AI decides      extract, classify, deduplicate, flag drift; rank, scope, decline, cluster unanswered questions
  AI recommends   tags and domain, merge suggestions, proposed wording updates, proposed units from gaps
  Human only      publish legal content, retire the source of record, resolve conflicts, approve gap units
Every step carries checks (pass/fail). The run is reported as counts, like the other evals.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import drift, gaps, ingest, retrieval, search, store, tracing, workflow

REPORT = Path(__file__).resolve().parent.parent / "evals" / "scenario_last_run.md"
DOCS = ["DOC-RX-001", "DOC-RX-002", "DOC-RX-003", "DOC-INS-001"]
CHANNELS = ["tasha", "member_chat"]

AI_DECIDES, AI_RECOMMENDS, HUMAN, TODAY = "AI decides", "AI recommends", "Human only", "Today (illustrative)"

GREAT = {
    "G1": "AI turns a messy source document into structured, tagged, cited units",
    "G2": "AI detects duplicates",
    "G3": "A consumer asks and gets an answer with a citation to the unit",
    "G4": "The same question from two roles is scoped to each role",
    "G5": "A question the knowledge cannot answer says so and lands in the author's queue",
    "G6": "A unit is flagged stale when its source changes",
    "G7": "AI does the extraction, matching and flagging; humans approve",
}


def _fx() -> dict:
    return store.load_json("fixtures.json")


def _check(name: str, passed: bool, detail: str = "") -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail}


def _refused(fn: Callable, *a) -> tuple[bool, str]:
    try:
        fn(*a)
    except PermissionError as exc:
        return True, str(exc)
    return False, "was allowed"


def _proposals(doc_id: str) -> list[dict]:
    rows = store.rows("SELECT * FROM proposals WHERE doc_id=? AND kind='unit' ORDER BY id", (doc_id,))
    for r in rows:
        r["payload"] = json.loads(r["payload_json"])
        r["routing_reasons"] = json.loads(r["routing_reasons_json"] or "[]")
        r["tags"] = json.loads(r["tags_json"] or "[]")
    return rows


def _proposal_for(doc_id: str, line: int) -> dict | None:
    return next((p for p in _proposals(doc_id) if line in p["payload"]["lines"]), None)


def _disclaimer_unit() -> dict | None:
    rows = store.rows("SELECT * FROM units WHERE doc_id='DOC-RX-001' AND line=2 AND status='approved'")
    return rows[0] if rows else None


def _brief(res: dict) -> dict:
    """What a channel got back, trimmed for display."""
    return {"outcome": res["outcome"], "message": res.get("message"), "evidence": res.get("evidence"),
            "units": [{k: u[k] for k in ("id", "title", "version", "text", "text_hash", "citation", "channels",
                                          "badge", "approved_by", "effective", "verbatim")} for u in res["units"]]}


# ---------- "Today": a search box over the raw files ----------

def raw_search(query: str) -> list[dict]:
    """What advocates have today: keyword match over every line of every document. No approval, no scope,
    no notion of which copy is current. Prefix match (4 letters) so 'pricing' finds 'prices'."""
    q = [t[:4] for t in retrieval.tokens(retrieval.expand(query)) if len(t) >= 4]
    used_by = _fx()["scenario_today"]["used_by"]
    hits = []
    for d in store.rows("SELECT * FROM documents ORDER BY doc_id"):
        for n, line in sorted(json.loads(d["lines_json"]).items(), key=lambda kv: int(kv[0])):
            words = re.findall(r"[a-z0-9]+", line["text"].lower())
            score = sum(any(w.startswith(p) for w in words) for p in q)
            if score:
                hits.append({"doc_id": d["doc_id"], "document": d["title"], "owner": d["owner"],
                             "doc_version": d["version"], "effective": d["effective"], "line": int(n),
                             "text": line["text"], "marker": line.get("marker"), "score": score,
                             "used_by_today": used_by.get(d["doc_id"], "unknown")})
    return sorted(hits, key=lambda h: -h["score"])


# ---------- Steps ----------

def s00_today() -> dict:
    store.empty()  # documents only: the pile before the platform
    q = _fx()["scenario_today"]["query"]
    hits = raw_search(q)
    legal = [h for h in hits if h["marker"] and "verbatim" in h["marker"].lower()]
    wordings = {h["text"] for h in legal}
    return {"summary": f"'{q}' over the raw files: {len(hits)} lines from {len({h['doc_id'] for h in hits})} documents, "
                       f"{len(wordings)} different legal wordings, and nothing says which one Legal approved.",
            "data": {"query": q, "hits": hits},
            "checks": [
                _check("three documents each hold a legal disclaimer", len({h['doc_id'] for h in legal}) == 3,
                       ", ".join(sorted({h['doc_id'] for h in legal}))),
                _check("three different wordings of the 'same' disclaimer", len(wordings) == 3),
                _check("no result can say which wording is current (nothing is approved)",
                       not store.rows("SELECT id FROM units WHERE status='approved'")),
            ]}


def s01_extract() -> dict:
    created = {d: ingest.ingest(d, "priya") for d in ("DOC-RX-001", "DOC-INS-001")}
    doc = store.document("DOC-RX-001")
    props = _proposals("DOC-RX-001")
    covered = sorted(n for p in props for n in p["payload"]["lines"])
    disc = _proposal_for("DOC-RX-001", 2)
    src = doc["lines"][2]["text"]
    return {"summary": f"Claude proposed {len(props)} units from the Rx Education Script and "
                       f"{len(created['DOC-INS-001'])} from the SOA procedure. Text is copied from the source line by "
                       "code and hashed. Legal lines are routed to the Legal approver. Nothing is published.",
            "data": {"proposals": [{k: p[k] for k in ("id", "doc_id", "line", "type", "domain", "tags", "confidence",
                                                      "route", "routing_reasons", "text")} | {"title": p["payload"]["title"]}
                                   for d in ("DOC-RX-001", "DOC-INS-001") for p in _proposals(d)]},
            "checks": [
                _check("every source line is in exactly one proposal", covered == sorted(doc["lines"]), str(covered)),
                _check("the disclaimer text is the source line, character for character",
                       disc is not None and disc["text_hash"] == store.text_hash(src)),
                _check("the disclaimer is classified verbatim and routed to Legal",
                       disc is not None and disc["verbatim"] == 1 and disc["route"] == "legal",
                       "; ".join(disc["routing_reasons"]) if disc else "no proposal"),
                _check("every proposal has a type and suggested tags/domain (for the author to confirm)",
                       all(p["type"] and p["domain"] for p in props)),
                _check("nothing is published by the AI", not store.rows("SELECT id FROM units")),
            ]}


def s02_not_served_yet() -> dict:
    q = _fx()["scenario_today"]["query"]
    res = search.search("tasha", q)
    return {"summary": "Before any human approves, search has nothing to serve: it answers only from approved units, "
                       "so it says so instead of falling back to the raw files.",
            "data": {"tasha": _brief(res)},
            "checks": [_check("search serves nothing before approval", res["outcome"] == "no_answer" and not res["units"]),
                       _check("it says so, with the next step", res.get("message") == search.DECLINE and bool(res.get("next_step")))]}


def s03_approve() -> dict:
    decisions = []
    for d in ("DOC-RX-001", "DOC-INS-001"):
        for p in _proposals(d):
            if p["status"] == "pending":
                out = workflow.review(p["id"], "priya", "accept")
                decisions.append({"proposal": p["id"], "by": "priya", "result": out["status"], "unit": out.get("unit_id")})
    disc = _proposal_for("DOC-RX-001", 2)
    waiting = disc is not None and store.rows("SELECT status FROM proposals WHERE id=?", (disc["id"],))[0]["status"] == "pending_legal"
    priya_refused, why = _refused(workflow.legal_decide, disc["id"], "priya", True) if disc else (False, "")
    for p in store.rows("SELECT id FROM proposals WHERE status='pending_legal' ORDER BY id"):
        out = workflow.legal_decide(p["id"], "dana", True)
        decisions.append({"proposal": p["id"], "by": "dana", "result": out["status"], "unit": out.get("unit_id")})
    u = _disclaimer_unit()
    legal_units = [store.rows("SELECT approved_by FROM units WHERE doc_id=? AND line=?", (p["doc_id"], p["line"]))
                   for d in ("DOC-RX-001", "DOC-INS-001") for p in _proposals(d) if p["route"] == "legal"]
    return {"summary": "Priya accepted the author-tier units (published) and sent the legal ones on. Her accept "
                       "published nothing legal; only Dana, the Legal approver, could publish the disclaimer.",
            "data": {"decisions": decisions, "disclaimer_unit": u and {k: u[k] for k in ("id", "version", "approved_by", "text")}},
            "checks": [
                _check("the author's accept leaves legal wording waiting for Legal", waiting),
                _check("the author cannot publish legal wording (refused by the API)", priya_refused, why),
                _check("the disclaimer is published by the Legal approver", bool(u) and u["approved_by"] == "dana"),
                _check("every unit routed to Legal was published by Legal",
                       bool(legal_units) and all(x and x[0]["approved_by"] == "dana" for x in legal_units),
                       f"{len(legal_units)} Legal-tier units"),
                _check("the published text still hashes to the source line",
                       bool(u) and u["text_hash"] == store.text_hash(store.source_line("DOC-RX-001", 2)["text"])),
            ]}


def s04_duplicates() -> dict:
    for d in ("DOC-RX-002", "DOC-RX-003"):
        ingest.ingest(d, "priya")
    u = _disclaimer_unit()
    pairs = store.rows("SELECT * FROM pairs WHERE new_doc_id IN ('DOC-RX-002','DOC-RX-003') ORDER BY id")
    for p in pairs:
        p["diff"] = json.loads(p.pop("diff_json") or "{}")
    by = {(p["new_doc_id"], p["new_line"]): p for p in pairs}
    reg, web = by.get(("DOC-RX-002", 2)), by.get(("DOC-RX-003", 1))
    refill = by.get(("DOC-RX-002", 3))
    return {"summary": "The regional script and the website page were ingested. Embeddings found candidates and Claude "
                       "labelled each pair: both variant disclaimers are the same statement as the approved unit, "
                       "worded differently, with a word diff. The refill line shares words but is a different statement.",
            "data": {"pairs": pairs},
            "checks": [
                _check("regional disclaimer matched to the approved unit as the same statement",
                       bool(reg and u) and reg["existing_unit"] == u["id"] and reg["label"] == "drift",
                       f"similarity {reg['similarity']:.2f}" if reg else "no pair"),
                _check("website disclaimer matched to the approved unit as the same statement",
                       bool(web and u) and web["existing_unit"] == u["id"] and web["label"] == "drift",
                       f"similarity {web['similarity']:.2f}" if web else "no pair"),
                _check("identical greeting found by hash, no model", (by.get(("DOC-RX-002", 1)) or {}).get("label") == "identical"),
                _check("the refill line is not called a duplicate (shares words, different rule)",
                       refill is None or refill["label"] not in ("drift", "identical")),
                _check("nothing merged or retired by the AI", len(store.rows("SELECT id FROM units WHERE status='approved' AND doc_id='DOC-RX-001'")) >= 1
                       and not store.rows("SELECT id FROM units WHERE doc_id IN ('DOC-RX-002','DOC-RX-003')")),
            ]}


def s05_one_source() -> dict:
    recs, decisions = [], []
    for p in store.rows("SELECT * FROM pairs WHERE new_doc_id IN ('DOC-RX-002','DOC-RX-003') AND label IN ('drift','identical')"):
        prop = _proposal_for(p["new_doc_id"], p["new_line"])
        if not prop or prop["status"] != "pending":
            continue
        rec = (f"{p['new_doc_id']} line {p['new_line']} says the same as {p['existing_unit']}: do not publish a second "
               f"copy; point this copy at {p['existing_unit']}.")
        recs.append(rec)
        workflow.review(prop["id"], "priya", "reject", reason="other", note=f"same statement as {p['existing_unit']}; one approved unit serves every channel")
        decisions.append({"proposal": prop["id"], "by": "priya", "decision": "reject (kept one source)", "existing": p["existing_unit"]})
    wordings = {store.source_line(d, n)["text"] for d, n in (("DOC-RX-001", 2), ("DOC-RX-002", 2), ("DOC-RX-003", 1))}
    approved = [u for u in store.rows("SELECT * FROM units WHERE status='approved'") if u["text"] in wordings]
    return {"summary": "Claude recommended keeping one source; Priya confirmed each recommendation. One approved "
                       "disclaimer now exists; the variants were not published, and the reason is recorded.",
            "data": {"recommendations": recs, "decisions": decisions},
            "checks": [
                _check("a merge recommendation for each variant", len(recs) >= 2, f"{len(recs)} recommendations"),
                _check("exactly one approved disclaimer across the three documents", len(approved) == 1,
                       ", ".join(u["id"] for u in approved)),
                _check("each human decision has a recorded reason",
                       all(r["reason"] for r in store.rows("SELECT reason FROM proposals WHERE status='rejected'"))),
            ]}


def s06_consume() -> dict:
    q = _fx()["scenario_today"]["query"]
    res = search.search_all_channels(q, CHANNELS)
    u = _disclaimer_unit()
    got = {r: x["units"] for r, x in res.items()}
    same = all(len(v) == 1 for v in got.values()) and len({(v[0]["id"], v[0]["version"], v[0]["text_hash"]) for v in got.values()}) == 1
    first = got["tasha"][0] if got.get("tasha") else {}
    return {"summary": f"The same search, '{q}', now returns one approved unit in every channel, word for word, with "
                       "its citation, version, approver and the channels that use it.",
            "data": {r: _brief(x) for r, x in res.items()},
            "checks": [
                _check("advocate gets exactly one unit", len(got.get("tasha", [])) == 1),
                _check("member chat gets the same unit, version and hash", same),
                _check("the answer cites the unit and its source line",
                       first.get("citation", {}).get("source") == "Rx Education Script, line 2", str(first.get("citation"))),
                _check("the answer lists the channels that use it", set(CHANNELS) <= set(first.get("channels", []))),
                _check("served text is the approved text, word for word", bool(u) and first.get("text_hash") == u["text_hash"]),
            ]}


def s07_scope() -> dict:
    fx = _fx()["scenario_today"]
    q, soa = fx["query"], fx["scope_question"]
    leo_rx, leo_soa, tasha_soa = search.search("leo", q), search.search("leo", soa), search.search("tasha", soa)
    return {"summary": "Same questions, two roles. The insurance advocate gets nothing from the pharmacy knowledge base "
                       "and gets the SOA procedure; the pharmacy advocate gets the disclaimer and not the SOA procedure.",
            "data": {"leo: " + q: _brief(leo_rx), "leo: " + soa: _brief(leo_soa), "tasha: " + soa: _brief(tasha_soa)},
            "checks": [
                _check("insurance advocate gets no pharmacy unit", leo_rx["outcome"] == "no_answer" and not leo_rx["units"]),
                _check("insurance advocate gets the SOA unit, cited",
                       leo_soa["outcome"] in ("answer", "composed") and all(x["knowledge_base"] == "insurance" for x in leo_soa["units"])),
                _check("pharmacy advocate gets no insurance unit", tasha_soa["outcome"] == "no_answer" and not tasha_soa["units"]),
            ]}


def s08_gaps() -> dict:
    qs = _fx()["scenario_today"]["gap_questions"]
    asked = {q: search.search("tasha", q) for q in qs}
    proposals = gaps.propose_from_gaps()
    mine = next((p for p in proposals if set(qs) <= set(p["questions"])), None)
    status = store.rows("SELECT status FROM proposals WHERE id=?", (mine["proposal"],))[0]["status"] if mine else None
    # Read the sorted log before the re-check below: that search logs the question again, unsorted.
    log = store.rows("SELECT role, query, triage, triage_units_json FROM gap_log ORDER BY id")
    again = search.search("tasha", qs[0])
    known = {_fx()["scenario_today"]["query"].lower(), _fx()["scenario_today"]["scope_question"].lower()}
    drafted_known = [q for p in proposals for q in p["questions"] if q.lower() in known]
    access = store.rows("SELECT * FROM escalations WHERE kind='access_question' AND assigned_to='sam'")
    return {"summary": "Before drafting, every logged question was sorted. Questions answered since approval need nothing; "
                       "questions answered in a knowledge base the asker can't read went to Sam (granting access is human "
                       "only). The real gap, three questions no approved unit answers, was grouped into one draft for "
                       "Priya's queue. It is not served until a human approves.",
            "data": {"asked": {q: _brief(r) for q, r in asked.items()}, "proposals": proposals,
                     "triage": [{"role": g["role"], "query": g["query"], "sorted as": g["triage"],
                                 "units": json.loads(g["triage_units_json"] or "[]")} for g in log],
                     "access_questions": [a["query"] for a in access]},
            "checks": [
                _check("each unanswerable question is declined with the next step",
                       all(r["outcome"] == "no_answer" and r.get("next_step") for r in asked.values())),
                _check("the three questions are grouped into one draft", mine is not None,
                       f"{len(proposals)} draft(s): " + " | ".join(str(p['questions']) for p in proposals)),
                _check("the draft waits in the author's queue", status == "pending"),
                _check("the draft is not served", again["outcome"] == "no_answer"),
                _check("no draft for a question that approved units already answer (here or in another knowledge base)",
                       not drafted_known, ", ".join(drafted_known) or "none"),
                _check("questions answered in another knowledge base go to the admin as a question", len(access) >= 1,
                       "; ".join(a["query"] for a in access)),
            ]}


def s09_legal_revises() -> dict:
    f = _fx()["source_edit_disclaimer"]
    store.set_source_line(f["doc_id"], f["line"], f["new_text"])
    flagged = drift.check_sources()
    u = store.rows("SELECT * FROM units WHERE doc_id='DOC-RX-001' AND line=2")[0]
    res = search.search_all_channels(_fx()["scenario_today"]["query"], CHANNELS)
    copies = store.rows("SELECT new_doc_id, new_line, label FROM pairs WHERE existing_unit=? AND label IN ('drift','identical')", (u["id"],))
    served = [x["units"][0] for x in res.values() if x["units"]]
    diff = next((x["diff"] for x in flagged if x["unit_id"] == u["id"]), {})
    return {"summary": "Legal revised the disclaimer in the source document. The AI flagged the unit stale, proposed the "
                       "new wording as a diff and alerted Dana. Until she approves, every channel keeps serving the "
                       "approved wording, marked Under review. The platform also knows where the old copies live.",
            "data": {"flagged": flagged, "channels_now": {r: _brief(x) for r, x in res.items()},
                     "old_copies_outside_the_platform": copies},
            "checks": [
                _check("the unit is flagged stale when its source changes", u["under_review"] == 1),
                _check("the fix is proposed as a word diff", "preferred pharmacy." in " ".join(diff.get("added", [])), str(diff)),
                _check("the Legal approver is alerted", any(x["alerted"] == "dana" for x in flagged)),
                _check("channels keep serving the approved v1, marked Under review",
                       len(served) == 2 and all(s["version"] == 1 and s["badge"] == "Under review" for s in served)),
                _check("the old copies are known (regional script, website)",
                       {(c["new_doc_id"], c["new_line"]) for c in copies} >= {("DOC-RX-002", 2), ("DOC-RX-003", 1)}),
            ]}


def s10_publish_revision() -> dict:
    u = _disclaimer_unit()
    refused, why = _refused(drift.approve_revision, u["id"], "priya")
    out = drift.approve_revision(u["id"], "dana")
    res = search.search_all_channels(_fx()["scenario_today"]["query"], CHANNELS)
    new_src = store.source_line("DOC-RX-001", 2)["text"]
    served = [x["units"][0] for x in res.values() if x["units"]]
    return {"summary": f"Dana approved the new wording. It is version {out['version']}, and the very next search in "
                       "every channel returns it. One change, made once, reached every channel.",
            "data": {"published": out, "channels_now": {r: _brief(x) for r, x in res.items()}},
            "checks": [
                _check("the author cannot publish a legal revision (refused by the API)", refused, why),
                _check("every channel serves v2 on the next search", len(served) == 2 and all(s["version"] == 2 for s in served)),
                _check("every channel serves the same text, word for word as the revised source",
                       len({s["text_hash"] for s in served}) == 1 and served[0]["text"] == new_src),
                _check("no Under review badge after approval", all(not s["badge"] for s in served)),
                _check("the old version waits for a person; it is not retired automatically",
                       out["old_version_status"] == "pending_retirement"),
            ]}


def s11_retire_and_audit() -> dict:
    u = _disclaimer_unit()
    refused, why = _refused(drift.retire_version, u["id"], 1, "priya")
    drift.retire_version(u["id"], 1, "dana")
    versions = store.rows("SELECT version, status, approved_by FROM unit_versions WHERE unit_id=? ORDER BY version", (u["id"],))
    log = store.rows("SELECT actor, action, target FROM audit ORDER BY id")
    publishes = [r for r in log if r["action"] in ("publish", "publish_revision", "retire_version")]
    human = {r["actor"] for r in publishes}
    return {"summary": "Dana retired version 1. The audit log shows every human decision; every publish, revision "
                       "and retirement was made by a person, never by the AI.",
            "data": {"versions": versions, "human_decisions": [r for r in log if r["actor"] in ("priya", "dana")]},
            "checks": [
                _check("only the Legal approver can retire a version (refused for the author)", refused, why),
                _check("version 1 retired, version 2 approved",
                       [(v["version"], v["status"]) for v in versions] == [(1, "retired"), (2, "approved")]),
                _check("every publish, revision and retirement was made by a person", bool(publishes) and human <= {"priya", "dana"},
                       f"{len(publishes)} actions by {sorted(human)}"),
            ]}


def s12_conflict() -> dict:
    """An older FAQ, approved earlier on the author tier, contradicts the disclaimer (made up)."""
    store.load_units([_fx()["conflict_unit"]])
    q = "do drug prices change during the plan year"
    before = search.search("tasha", q)
    esc = store.rows("SELECT * FROM escalations WHERE kind='conflict' AND status='open' ORDER BY id DESC")
    u = _disclaimer_unit()
    refused, why = (_refused(workflow.resolve_conflict, esc[0]["id"], "priya", u["id"], "x") if esc else (False, "no escalation"))
    out = workflow.resolve_conflict(esc[0]["id"], "dana", u["id"], "Prices can change during the year; the FAQ is wrong.") if esc else {}
    after = search.search("tasha", q)
    faq = store.rows("SELECT status FROM units WHERE id='U-RX-090'")[0]["status"]
    return {"summary": "An older FAQ says prices are fixed for the year; the disclaimer says they can change. Search did "
                       "not pick a winner: it declined and sent both units to Dana. She kept the disclaimer and withdrew "
                       "the FAQ, with a note, and the same question is answered again.",
            "data": {"before": _brief(before), "escalation": esc[0]["units_json"] if esc else None, "decision": out,
                     "after": _brief(after)},
            "checks": [
                _check("search declines and escalates the conflict to the Legal approver",
                       before["outcome"] == "no_answer" and before.get("escalated_to") == "dana",
                       ", ".join(before.get("conflicting_units", []))),
                _check("only the Legal approver can resolve it (refused for the author)", refused, why),
                _check("the losing unit is withdrawn, with the decision recorded", faq == "withdrawn" and
                       bool(store.rows("SELECT id FROM audit WHERE action='conflict_resolved' AND actor='dana'"))),
                _check("the same question is answered again, with the unit Legal kept and never the withdrawn one",
                       after["outcome"] in ("answer", "composed") and u["id"] in [x["id"] for x in after["units"]]
                       and "U-RX-090" not in [x["id"] for x in after["units"]],
                       ", ".join(x["id"] for x in after["units"])),
            ]}


STEPS = [
    {"id": "S00", "fn": s00_today, "journey": "Current finding journey 1–4; current knowledge journey 3–5", "tier": TODAY, "actor": "Advocate today", "great": [],
     "title": "Today: search the raw files"},
    {"id": "S01", "fn": s01_extract, "journey": "Journey A1–A3", "tier": AI_DECIDES, "actor": "Claude (on Priya's request)", "great": ["G1", "G7"],
     "title": "AI extracts and classifies units from the source document"},
    {"id": "S02", "fn": s02_not_served_yet, "journey": "Journey B3 (decline); constitution: never answer from an unapproved unit", "tier": AI_DECIDES, "actor": "Search", "great": ["G7"],
     "title": "Nothing unapproved is served"},
    {"id": "S03", "fn": s03_approve, "journey": "Journey A4–A5 (pause points: author, Legal approver)", "tier": HUMAN, "actor": "Priya (author), Dana (Legal)", "great": ["G7"],
     "title": "Humans approve; legal wording only by Legal"},
    {"id": "S04", "fn": s04_duplicates, "journey": "Journey A2–A3 (deduplicate; drift proposal with diff)", "tier": AI_DECIDES, "actor": "Claude + embeddings", "great": ["G2", "G7"],
     "title": "AI finds the duplicate wordings"},
    {"id": "S05", "fn": s05_one_source, "journey": "Journey A3, A6 (merge suggestion; publish once)", "tier": AI_RECOMMENDS, "actor": "Claude recommends, Priya confirms", "great": ["G2", "G7"],
     "title": "Keep one source: AI recommends, the author confirms"},
    {"id": "S06", "fn": s06_consume, "journey": "Journey B1, B4, B6 (stretch S1)", "tier": AI_DECIDES, "actor": "Advocate and member chat", "great": ["G3"],
     "title": "The same search: one approved unit, cited, in every channel"},
    {"id": "S07", "fn": s07_scope, "journey": "Journey B2, B5", "tier": AI_DECIDES, "actor": "Pharmacy and insurance advocates", "great": ["G4"],
     "title": "Two roles, answers scoped to each"},
    {"id": "S08", "fn": s08_gaps, "journey": "Journey C1–C3, C5; B7 side step (access, human only)", "tier": AI_RECOMMENDS, "actor": "Search, then Claude drafts for Priya", "great": ["G5"],
     "title": "No answer: say so, log it, draft a unit for the author"},
    {"id": "S09", "fn": s09_legal_revises, "journey": "Journey D1–D2, D3 case 1 (stretch S2)", "tier": AI_DECIDES, "actor": "Drift check, alert to Dana", "great": ["G6", "G7"],
     "title": "Legal revises the source: the unit is flagged stale"},
    {"id": "S10", "fn": s10_publish_revision, "journey": "Journey D3 case 3, D4", "tier": HUMAN, "actor": "Dana (Legal)", "great": ["G6", "G7"],
     "title": "Legal approves: every channel picks up the new unit at once"},
    {"id": "S11", "fn": s11_retire_and_audit, "journey": "Journey A6 (a human retires the old version)", "tier": HUMAN, "actor": "Dana (Legal)", "great": ["G7"],
     "title": "Retire the old version; the audit trail"},
    {"id": "S12", "fn": s12_conflict, "journey": "Journey B3 (conflict of authority, human only)", "tier": HUMAN, "actor": "Search escalates, Dana (Legal) decides", "great": ["G7"],
     "title": "A conflict of authority: Legal decides, not the AI"},
]

_state = {"next": 0, "run_id": None, "results": []}


def reset_progress() -> None:
    _state.update(next=0, run_id=None, results=[])


def outline() -> dict:
    return {"steps": [{k: s[k] for k in ("id", "title", "tier", "actor", "great", "journey")} for s in STEPS],
            "great": GREAT, "next": _state["next"], "results": _state["results"]}


def run_step(n: int) -> dict:
    """Run step n on the current state. Steps run in order; step 0 starts a fresh run (documents only)."""
    if n == 0:
        reset_progress()
        _state["run_id"] = "scenario-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    elif n != _state["next"]:
        raise ValueError(f"run step {_state['next']} next (steps run in order; step 0 starts over)")
    s = STEPS[n]
    with tracing.run(_state["run_id"]):
        try:
            out = s["fn"]()
        except Exception as exc:  # a step that breaks is a failed check, shown, never hidden
            out = {"summary": f"Step failed: {type(exc).__name__}: {exc}", "data": {},
                   "checks": [_check("step ran", False, f"{type(exc).__name__}: {exc}")]}
    res = {"n": n, **{k: s[k] for k in ("id", "title", "tier", "actor", "great", "journey")}, **out}
    _state["results"].append(res)
    _state["next"] = n + 1
    return res


def scorecard(results: list[dict], run_id: str | None) -> dict:
    by_tier: dict[str, dict] = {}
    for r in results:
        t = by_tier.setdefault(r["tier"], {"passed": 0, "total": 0})
        t["passed"] += sum(c["passed"] for c in r["checks"])
        t["total"] += len(r["checks"])
    great = {g: all(c["passed"] for r in results if g in r["great"] for c in r["checks"])
             and any(g in r["great"] for r in results) for g in GREAT}
    calls = tracing.rows("SELECT llm_calls, input_tokens, output_tokens, latency_ms FROM traces WHERE run_id=?", (run_id,)) if run_id else []
    return {"checks_passed": sum(t["passed"] for t in by_tier.values()), "checks_total": sum(t["total"] for t in by_tier.values()),
            "by_tier": by_tier, "great": great,
            "model_calls": sum(c["llm_calls"] or 0 for c in calls),
            "tokens": [sum(c["input_tokens"] or 0 for c in calls), sum(c["output_tokens"] or 0 for c in calls)]}


def run_all(runs: int = 1) -> dict:
    """Run the whole scenario `runs` times from scratch (model output varies, so ranges are reported).
    Returns the last run in full plus per-check pass counts across runs; writes the report."""
    history = []
    for _ in range(runs):
        for n in range(len(STEPS)):
            run_step(n)
        history.append({"run_id": _state["run_id"], "steps": list(_state["results"]),
                        "scorecard": scorecard(_state["results"], _state["run_id"])})
    REPORT.write_text(render(history), encoding="utf-8")
    last = history[-1]
    return {"run_id": last["run_id"], "runs": runs, "scorecard": last["scorecard"], "steps": last["steps"],
            "per_run": [h["scorecard"]["checks_passed"] for h in history], "checks_total": last["scorecard"]["checks_total"],
            "check_counts": _check_counts(history)}


def _check_counts(history: list[dict]) -> list[dict]:
    out = []
    for i, step in enumerate(history[-1]["steps"]):
        for j, c in enumerate(step["checks"]):
            n = sum(1 for h in history if i < len(h["steps"]) and j < len(h["steps"][i]["checks"])
                    and h["steps"][i]["checks"][j]["passed"])
            out.append({"step": step["id"], "tier": step["tier"], "check": c["name"], "passed_runs": n, "runs": len(history)})
    return out


def render(history: list[dict]) -> str:
    last, runs = history[-1], len(history)
    card, results = last["scorecard"], last["steps"]
    counts = _check_counts(history)
    out = [f"# Scenario run: one disclaimer, three wordings", "",
           f"Made-up data. Live models. {runs} run(s) from scratch; counts, not percentages. Last run: {last['run_id']}. "
           "Regenerate: `POST /scenario/run?runs=3` or `python -m api.scenario 3`.", "",
           f"**Checks passed per run: {', '.join(str(h['scorecard']['checks_passed']) for h in history)} of {card['checks_total']}.** "
           f"Last run: {card['model_calls']} model calls; tokens in/out {card['tokens'][0]}/{card['tokens'][1]}.", "",
           "| Who decides (brief p. 12) | Checks passed, last run |", "|---|---|"]
    out += [f"| {t} | {v['passed']} of {v['total']} |" for t, v in card["by_tier"].items()]
    out += ["", "| 'Great' looks like (brief p. 11) | Every run | Last run |", "|---|---|---|"]
    for g in GREAT:
        every = all(h["scorecard"]["great"][g] for h in history)
        out.append(f"| {GREAT[g]} | {'yes' if every else 'no'} | {'yes' if card['great'][g] else 'NO'} |")
    flaky = [c for c in counts if c["passed_runs"] < c["runs"]]
    out += ["", f"## Checks that failed in at least one run ({len(flaky)})", ""]
    out += [f"- {c['step']} ({c['tier']}): {c['check']}: passed {c['passed_runs']} of {c['runs']}" for c in flaky] or ["- none"]
    for r in results:
        out += ["", f"## {r['id']} {r['title']}", f"*{r['tier']} · {r['actor']} · {r['journey']}*", "", r["summary"], ""]
        for c in r["checks"]:
            n = next(x["passed_runs"] for x in counts if x["step"] == r["id"] and x["check"] == c["name"])
            out.append(f"- {'PASS' if c['passed'] else 'FAIL'} {c['name']} ({n}/{runs} runs)" + (f": {c['detail']}" if c["detail"] else ""))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(".env")
    import sys
    r = run_all(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    print("checks passed per run:", r["per_run"], "of", r["checks_total"])
    for c in r["check_counts"]:
        if c["passed_runs"] < c["runs"]:
            print(f"  {c['step']} {c['check']}: {c['passed_runs']}/{c['runs']}")
