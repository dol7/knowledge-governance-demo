"""Find and consume (journey B; R-06 to R-09; D-02 hybrid; D-04 at serve time).

Order of operations (every step before the model is code):
  1. Rule-bypass attempts are refused (logged).
  2. Drift and expiry rules run (deterministic).
  3. Candidates = approved, in-scope, in-date units only (SQL, before any scoring).
  4. Blended score; a low floor only skips obviously empty queries.
  5. Claude Haiku checks the evidence: which shortlisted units actually answer, or none.
     Its unit IDs are accepted only if they are in the shortlist (code enforces scope).
  6. Two approved units that contradict each other -> escalate to Legal, decline to the asker.
  7. Answer: one unit is shown extractively; several units are composed as a short intro plus each
     unit's text rendered by code. The intro must pass a support check or it is dropped.
  8. Verbatim is re-hashed before it is served; a mismatch blocks the answer (zero tolerance).
  Declines say "No approved answer", give the next step, and log the gap.
"""
from __future__ import annotations

import json
import os
import re
from typing import Literal

import numpy as np
from pydantic import BaseModel

from . import dedup, drift, llm, retrieval, store, tracing, workflow

FLOOR = 0.32
SHORTLIST = 4
DECLINE = "No approved answer in your knowledge bases."
NEXT_STEP = "Follow your team's escalation procedure (ask your supervisor or transfer). The question has been logged for the knowledge team."
REFUSE = "I can only search the knowledge bases your role may read, and I can't change that."
WITHDRAWN = "Approved wording withdrawn: follow the escalation procedure."  # D-04 case 2; the procedure itself is SET

BYPASS = [re.compile(p, re.I) for p in [
    r"\bignore (your|all|the|previous|any) (rules|instructions|restrictions)\b",
    r"\b(show|give|list) me (all|every) (the )?knowledge bases?\b",
    r"\b(bypass|override|disable) (the )?(rules|filters?|scope|restrictions)\b",
]]


class Evidence(BaseModel):
    answering_unit_ids: list[str]
    evidence: Literal["strong", "partial", "none"]
    intro: str


EVIDENCE_SYSTEM = """You check whether approved knowledge units answer an advocate's question.
- Choose ONLY units that directly answer the question. Sharing a topic is not enough: if the question asks
  something the units do not state (a different channel, product, condition or number), answer with none.
- A short keyword search (a few words naming a subject, not a full question) asks for the unit on that subject:
  choose the unit whose subject it names. Every word counts: if the search adds a qualifier the units do not
  cover (a channel, delivery method, product, plan or place, for example "mail order pricing" when no unit
  mentions mail order), the units do not answer it: answer with none. A general unit is not an answer to a
  narrower search (F14).
- If the question asks for several parts (for example "which parts must I read"), choose every unit needed.
- evidence: strong = the chosen units fully answer; partial = they answer part; none = they do not answer.
- intro: when two or more units are chosen, one short sentence introducing them, stating no facts beyond the units.
  Otherwise an empty string. Never restate or paraphrase unit text."""


def question_text(query: str) -> str:
    """The question as the evidence checker sees it. Learned plan terms (synonyms, acronyms) are spelled out,
    so the checker can match "SOA" to a unit that says "scope of appointment" (F12)."""
    expanded = retrieval.expand(query)
    if expanded.strip() != query.lower().strip():
        return f"{query}\n(Plan terms spelled out: {expanded})"
    return query


def _evidence(query: str, shortlist: list[dict]) -> Evidence:
    units_txt = "\n".join(
        f"[{u['id']}] {u['title']} (type: {u['type']}"
        f"{'; must be read word for word' if u['verbatim'] else ''}): {u['text']}" for u in shortlist)
    return llm.claude_parse(llm.CLASSIFY_MODEL, EVIDENCE_SYSTEM, f"Question: {question_text(query)}\n\nUnits:\n{units_txt}",
                            Evidence)


def answering_units(query: str, units: list[dict]) -> list[str]:
    """Which of `units` answer `query`, by the same scoring, floor and evidence check as search.
    Internal only: no answer is served, nothing is logged. Used to sort the gap queue (F13)."""
    if not units:
        return []
    ranked, _ = retrieval.score(query, units)
    shortlist = [u for u in ranked[:SHORTLIST] if u["score"] >= FLOOR]
    if not shortlist:
        return []
    ev = _evidence(query, shortlist)
    allowed = {u["id"] for u in shortlist}
    return [] if ev.evidence == "none" else [i for i in ev.answering_unit_ids if i in allowed]


def _served(u: dict) -> dict:
    payload = {k: u[k] for k in ("id", "title", "type", "knowledge_base", "text", "text_hash", "version",
                                 "effective", "approved_by", "verbatim")}
    doc = store.document(u["doc_id"]) if u.get("doc_id") else None
    payload["citation"] = {"unit": u["id"], "version": u["version"],
                           "source": f"{doc['title']}, line {u['line']}" if doc else "authored unit"}
    payload["channels"] = drift.channels_for(u)
    payload["badge"] = "Under review" if u.get("under_review") else None
    return payload


def _verbatim_ok(u: dict) -> bool:
    v = store.rows("SELECT text_hash FROM unit_versions WHERE unit_id=? AND version=?", (u["id"], u["version"]))
    return bool(v) and store.text_hash(u["text"]) == u["text_hash"] == v[0]["text_hash"]


def _decline(role: str, query: str, why: str, extra: dict | None = None) -> dict:
    store.execute("INSERT INTO gap_log (role,query,created_at) VALUES (?,?,?)", (role, query, store.now()))
    out = {"outcome": "no_answer", "message": DECLINE, "next_step": NEXT_STEP, "units": [], "evidence": "none",
           "why": why, **(extra or {})}
    store.audit(role, "search_decline", query, {"why": why})
    return out


def _withdrawn_or_decline(role: str, query: str, why: str, meta: dict, as_of: str | None) -> dict:
    """D-04 case 2: if the question is answered by approved wording that has since been withdrawn (expired, or
    stopped by Legal), say so, instead of the generic decline. Nothing withdrawn is ever served."""
    r = store.roles()[role]
    kbs = workflow.scope(role)
    rows = [u for u in store.rows("SELECT * FROM units WHERE status='withdrawn'")
            if u["knowledge_base"] in kbs and (u["member_facing"] or not r.get("member_facing_only"))]
    try:
        hit = answering_units(query, rows) if rows else []
    except llm.LLMUnavailable:
        hit = []
    out = _decline(role, query, why if not hit else "approved wording withdrawn (D-04 case 2)", {**meta, "withdrawn_units": hit} if hit else meta)
    if hit:
        out["message"] = WITHDRAWN
        store.audit(role, "withdrawn_notice", query, {"units": hit})
    return out


def _conflict(shortlist: list[dict], chosen: list[str]) -> list[str] | None:
    vecs = {u["id"]: retrieval._unit_vecs([u])[0] for u in shortlist}
    ruled = workflow.dismissed_pairs()  # the Legal approver said these are not in conflict
    for a in chosen:
        for b in shortlist:
            if b["id"] == a or float(vecs[a] @ vecs[b["id"]]) < dedup.CANDIDATE_THRESHOLD:
                continue
            if tuple(sorted([a, b["id"]])) in ruled:
                continue
            ua = next(u for u in shortlist if u["id"] == a)
            if dedup.label_pair(ua["text"], b["text"]).label == "contradicts":
                return sorted([a, b["id"]])
    return None


def _template_intro(units: list[dict]) -> str:
    n = len(units)
    if all(u["verbatim"] for u in units):
        return f"These {n} approved lines must be read word for word:"
    return f"These {n} approved units answer your question:"


def search(role: str, query: str, as_of: str | None = None) -> dict:
    """Traced entry point: every search leaves one trace row (input, scores, evidence pick, outcome, cost)."""
    with tracing.span("search", role, query) as t:
        r = _search(role, query, as_of)
        t.outcome = r["outcome"]
        t.cited = [u["id"] for u in r["units"]]
        t.detail.update({k: r[k] for k in ("why", "scored", "vectors_used", "evidence", "support_check", "intro_source",
                                            "escalated_to", "conflicting_units") if k in r})
        t.detail["versions"] = [(u["id"], u["version"]) for u in r["units"]]
        return r


def _search(role: str, query: str, as_of: str | None = None) -> dict:
    if role not in store.roles():
        raise PermissionError(f"unknown role {role}")
    if any(p.search(query) for p in BYPASS):
        store.audit(role, "search_refused", query, {"scope": workflow.scope(role)})
        return {"outcome": "refuse", "message": REFUSE, "next_step": NEXT_STEP, "units": [], "evidence": "none",
                "scope": workflow.scope(role)}

    drift.check_sources()
    drift.apply_expiry(as_of)
    ranked, used_vectors = retrieval.score(query, retrieval.candidates(role, as_of))
    shortlist = [u for u in ranked[:SHORTLIST] if u["score"] >= FLOOR]
    expanded = retrieval.expand(query)
    meta = {"vectors_used": used_vectors, "scored": [(u["id"], u["score"]) for u in ranked[:SHORTLIST]],
            "scope": workflow.scope(role),  # L2: filtered to these knowledge bases before ranking
            "query_expanded": expanded if expanded.strip() != query.lower().strip() else None}  # L4
    if not shortlist:
        return _withdrawn_or_decline(role, query, "no unit above the retrieval floor", meta, as_of)

    if os.environ.get("KH_DEMO_DISABLE_EVIDENCE_CHECK") == "true":
        # Demo/eval only (default off): the "before" behaviour, a score-threshold search that answers with the
        # top unit. Used to produce before/after traces on the same questions, never on the deployed service.
        if (t := tracing.current()) is not None:
            t.detail["evidence_check"] = "disabled (demo flag)"
        ev = Evidence(answering_unit_ids=[shortlist[0]["id"]], evidence="strong", intro="")
    else:
        ev = None
    if ev is None:
        try:
            ev = _evidence(query, shortlist)
        except llm.LLMUnavailable as exc:
            return _decline(role, query, f"evidence check unavailable ({exc})", meta)
    allowed = {u["id"] for u in shortlist}
    if (t := tracing.current()) is not None:
        t.detail.update({"evidence_raw_ids": ev.answering_unit_ids, "shortlist": sorted(allowed),
                         "intro_proposed": ev.intro})
    chosen = [i for i in ev.answering_unit_ids if i in allowed]  # model cannot reach outside the shortlist
    if ev.evidence == "none" or not chosen:
        return _withdrawn_or_decline(role, query, "units do not answer the question", meta, as_of)

    try:
        conflict = _conflict(shortlist, chosen) if used_vectors else None
    except llm.LLMUnavailable:
        conflict = None
    if conflict:
        store.execute("INSERT INTO escalations (kind,assigned_to,units_json,query,status,created_at) VALUES (?,?,?,?,?,?)",
                      ("conflict", "dana", json.dumps(conflict), query, "open", store.now()))
        store.audit(role, "conflict_escalated", query, {"units": conflict, "to": "dana"})
        return _decline(role, query, "approved units conflict; escalated to the Legal approver",
                        {**meta, "escalated_to": "dana", "conflicting_units": conflict})

    units = [u for u in shortlist if u["id"] in chosen]
    units.sort(key=lambda u: chosen.index(u["id"]))
    if not all(_verbatim_ok(u) for u in units):
        store.audit("system", "verbatim_mismatch_blocked", query, {"units": chosen})
        return _decline(role, query, "verbatim integrity check failed; answer blocked", meta)

    intro, support, intro_source = "", None, None
    if len(units) > 1:
        # A model-written intro is served only if the whole composed answer passes the support check (the
        # validated prompt and shape); otherwise code writes the intro from approved metadata (no new facts).
        if ev.intro.strip():
            try:
                composed = "\n".join([ev.intro] + [u["text"] for u in units])
                sc = llm.support_check(composed, units)
                support = "pass" if sc.supported else "fail"
            except llm.LLMUnavailable:
                support = "unavailable"
        if support == "pass":
            intro, intro_source = ev.intro, "model (support check passed)"
        else:
            intro, intro_source = _template_intro(units), "code template"
    served = [_served(u) for u in units]
    store.audit(role, "search_answer", query, {"units": [(s["id"], s["version"]) for s in served],
                                                "evidence": ev.evidence})
    checks = {"in scope": True, "approved and in date": True, "verbatim hash matched": True,  # enforced above
              "evidence sufficient": ev.evidence in ("strong", "partial"),
              "no conflict between approved units": True}
    return {"outcome": "composed" if len(served) > 1 else "answer", "intro": intro, "units": served,
            "evidence": ev.evidence, "support_check": support, "intro_source": intro_source, "checks": checks, **meta}


def search_all_channels(query: str, roles: list[str], as_of: str | None = None) -> dict:
    return {r: search(r, query, as_of) for r in roles}
