"""Gap to unit (journey C; R-09, R-11). Unanswered questions are clustered and, for repeated
questions, Claude drafts ONE proposed unit for the author's queue. Nothing is published or served.

Triage first (F13). A logged "no answer" is one of three things, and only one of them is a content gap:
  answered_now   an approved unit in the asker's scope answers it now (it was declined before approval);
                 nothing to write, so no draft.
  other_kb       an approved unit answers it, but in a knowledge base the asker can't read. That is an access
                 or routing question, and granting access is human only (brief p. 12), so it goes to the
                 platform admin as a question, never to the author as a draft.
  content_gap    nothing approved answers it anywhere: cluster it, and draft for repeated questions.
"""
from __future__ import annotations

import json

import numpy as np

from . import llm, retrieval, search, store, workflow

CLUSTER_SIMILARITY = 0.75
MIN_CLUSTER = 2


def triage(actor: str = "system") -> dict[str, list[dict]]:
    """Sort every untriaged gap into answered_now / other_kb / content_gap. Internal checks only: the asker is
    never told what another knowledge base holds."""
    out: dict[str, list[dict]] = {"answered_now": [], "other_kb": [], "content_gap": []}
    seen: dict[tuple[str, str], tuple[str, list[str]]] = {}
    for g in store.rows("SELECT id, role, query FROM gap_log WHERE triage IS NULL ORDER BY id"):
        key = (g["role"], g["query"].strip().lower())
        if key not in seen:
            own = retrieval.candidates(g["role"])
            ids = search.answering_units(g["query"], own)
            if ids:
                seen[key] = ("answered_now", ids)
            else:
                scope = set(workflow.scope(g["role"]))
                others = [u for u in store.rows("SELECT * FROM units WHERE status='approved'")
                          if u["knowledge_base"] not in scope]
                ids = search.answering_units(g["query"], others)
                seen[key] = ("other_kb", ids) if ids else ("content_gap", [])
                if ids:
                    kbs = sorted({u["knowledge_base"] for u in others if u["id"] in ids})
                    store.execute("INSERT INTO escalations (kind,assigned_to,units_json,query,status,created_at) "
                                  "VALUES (?,?,?,?,?,?)", ("access_question", "sam", json.dumps(ids),
                                  f"{g['role']} asked: {g['query']} (answered in {', '.join(kbs)})", "open", store.now()))
        kind, ids = seen[key]
        store.execute("UPDATE gap_log SET triage=?, triage_units_json=? WHERE id=?", (kind, json.dumps(ids), g["id"]))
        out[kind].append({"id": g["id"], "role": g["role"], "query": g["query"], "units": ids})
    store.audit(actor, "gap_triage", "gap_log", {k: len(v) for k, v in out.items()})
    return out


def cluster() -> list[dict]:
    """Cluster content gaps only (run triage first)."""
    gaps = store.rows("SELECT id, role, query FROM gap_log WHERE triage='content_gap' ORDER BY id")
    if not gaps:
        return []
    vecs = np.array(llm.embed([g["query"] for g in gaps]), dtype=float)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    clusters: list[dict] = []
    for g, v in zip(gaps, vecs):
        best = max(clusters, key=lambda c: float(c["centroid"] @ v), default=None)
        if best is not None and float(best["centroid"] @ v) >= CLUSTER_SIMILARITY:
            best["members"].append(g)
            c = best["centroid"] * (len(best["members"]) - 1) + v
            best["centroid"] = c / np.linalg.norm(c)
        else:
            clusters.append({"centroid": v, "members": [g]})
    out = []
    for i, c in enumerate(clusters, 1):
        for m in c["members"]:
            store.execute("UPDATE gap_log SET cluster_id=? WHERE id=?", (i, m["id"]))
        out.append({"cluster_id": i, "size": len(c["members"]), "questions": [m["query"] for m in c["members"]]})
    return sorted(out, key=lambda c: -c["size"])


def propose_from_gaps(actor: str = "system") -> list[dict]:
    triage(actor)
    proposals = []
    for c in cluster():
        if c["size"] < MIN_CLUSTER:
            continue
        draft = llm.propose_from_gap(c["questions"])
        pid = store.execute(
            "INSERT INTO proposals (kind,text,text_hash,type,verbatim,route,routing_reasons_json,status,payload_json,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("gap_unit", draft.proposed_text, store.text_hash(draft.proposed_text), draft.type, 0, "author",
             json.dumps(["drafted from unanswered questions; the author decides (journey C4)"]), "pending",
             json.dumps({"title": draft.title, "questions": c["questions"], "cluster_id": c["cluster_id"],
                         "knowledge_base": "pharmacy"}), store.now()))
        store.audit(actor, "gap_proposal", f"proposal:{pid}", {"cluster": c["cluster_id"], "size": c["size"]})
        proposals.append({"proposal": pid, "title": draft.title, "text": draft.proposed_text, "questions": c["questions"]})
    return proposals
