"""Gap to unit (journey C; R-09, R-11). Unanswered questions are clustered and, for repeated
questions, Claude drafts ONE proposed unit for the author's queue. Nothing is published or served."""
from __future__ import annotations

import json

import numpy as np

from . import llm, store

CLUSTER_SIMILARITY = 0.75
MIN_CLUSTER = 2


def cluster() -> list[dict]:
    gaps = store.rows("SELECT id, role, query FROM gap_log ORDER BY id")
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
