"""Stale and drift rule for published units (D-04, R-12). Deterministic.

Case 1: the source changed, new wording not yet approved, no date passed:
        keep serving the last approved version with an "Under review" badge; alert the approver.
Case 2: the effective date has passed (or Legal says stop): withdraw; consumers follow the escalation procedure.
Case 3: Legal approves the new wording: publish version N+1; every channel reads it on the next query;
        the old version waits for a human to retire it.
"""
from __future__ import annotations

import json
from datetime import date

from . import dedup, store


def channels_for(unit: dict) -> list[str]:
    out = []
    for r in store.roles().values():
        if unit["knowledge_base"] in r["reads"] and "search" in r["can"]:
            if r.get("member_facing_only") and not unit["member_facing"]:
                continue
            out.append(r["id"])
    return out


def check_sources(actor: str = "system") -> list[dict]:
    """Case 1: flag approved units whose source line changed. Proposes the fix as a diff; publishes nothing."""
    flagged = []
    for u in store.rows("SELECT * FROM units WHERE status='approved' AND doc_id IS NOT NULL AND under_review=0"):
        src = store.source_line(u["doc_id"], u["line"])["text"]
        if store.text_hash(src) == u["text_hash"]:
            continue
        approver = "dana" if u["verbatim"] else "priya"
        store.execute("UPDATE units SET under_review=1, pending_text=? WHERE id=?", (src, u["id"]))
        diff = dedup.word_diff(u["text"], src)
        store.execute("INSERT INTO proposals (kind,doc_id,line,text,text_hash,type,verbatim,route,routing_reasons_json,"
                      "status,payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("drift_fix", u["doc_id"], u["line"], src, store.text_hash(src), u["type"], u["verbatim"],
                       "legal" if u["verbatim"] else "author", json.dumps(["source changed (drift)"]), "pending",
                       json.dumps({"unit_id": u["id"], "diff": diff, "channels": channels_for(u)}), store.now()))
        store.execute("INSERT INTO escalations (kind,assigned_to,units_json,query,status,created_at) VALUES (?,?,?,?,?,?)",
                      ("drift", approver, json.dumps([u["id"]]), None, "open", store.now()))
        store.audit(actor, "drift_flag", u["id"], {"diff": diff, "alerted": approver})
        flagged.append({"unit_id": u["id"], "diff": diff, "alerted": approver, "channels": channels_for(u)})
    return flagged


def apply_expiry(as_of: str | None = None, actor: str = "system") -> list[str]:
    """Case 2: withdraw units whose expiry date has passed."""
    today = as_of or date.today().isoformat()
    withdrawn = []
    for u in store.rows("SELECT id, expires FROM units WHERE status='approved' AND expires IS NOT NULL"):
        if u["expires"] < today:
            store.execute("UPDATE units SET status='withdrawn' WHERE id=?", (u["id"],))
            store.audit(actor, "withdraw_expired", u["id"], {"expired": u["expires"], "as_of": today})
            withdrawn.append(u["id"])
    return withdrawn


def approve_revision(unit_id: str, actor: str) -> dict:
    """Case 3: the approver publishes the pending wording as a new version. Legal wording needs Legal."""
    u = store.rows("SELECT * FROM units WHERE id=?", (unit_id,))[0]
    if not u["under_review"] or not u["pending_text"]:
        raise ValueError("no pending revision for this unit")
    role = store.roles()[actor]
    needed = "approve_legal" if u["verbatim"] else "review_proposals"
    if needed not in role["can"]:
        raise PermissionError(f"{actor} cannot approve this revision (needs {needed})")
    new_v, text = u["version"] + 1, u["pending_text"]
    h = store.text_hash(text)
    store.execute("UPDATE unit_versions SET status='pending_retirement' WHERE unit_id=? AND version=?", (unit_id, u["version"]))
    store.execute("INSERT INTO unit_versions VALUES (?,?,?,?,?,?,?,?)",
                  (unit_id, new_v, text, h, "approved", date.today().isoformat(), actor, store.now()))
    store.execute("UPDATE units SET text=?, text_hash=?, version=?, under_review=0, pending_text=NULL, approved_by=?, "
                  "effective=? WHERE id=?", (text, h, new_v, actor, date.today().isoformat(), unit_id))
    store.execute("UPDATE proposals SET status='approved', decided_by=? WHERE kind='drift_fix' AND status='pending' "
                  "AND json_extract(payload_json,'$.unit_id')=?", (actor, unit_id))
    store.execute("UPDATE escalations SET status='resolved' WHERE kind='drift' AND status='open' "
                  "AND units_json LIKE ?", (f'%"{unit_id}"%',))
    store.audit(actor, "publish_revision", unit_id, {"version": new_v})
    return {"unit_id": unit_id, "version": new_v, "old_version_status": "pending_retirement"}


def retire_version(unit_id: str, version: int, actor: str) -> None:
    """Only a human with retire rights retires a version (never automatic)."""
    if "retire" not in store.roles()[actor]["can"]:
        raise PermissionError(f"{actor} cannot retire")
    store.execute("UPDATE unit_versions SET status='retired' WHERE unit_id=? AND version=? AND status='pending_retirement'",
                  (unit_id, version))
    store.audit(actor, "retire_version", unit_id, {"version": version})
