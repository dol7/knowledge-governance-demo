"""Human governance actions (R-04, R-05, R-06, R-14, D-03, D-09, journey B7). Every action is audited.

Two tiers (D-03): author-tier proposals are published by the author's accept; legal-tier proposals
wait for the Legal approver. Verbatim text cannot be edited by anyone here: a change to legal
wording comes from the source document and goes through drift (D-04).
"""
from __future__ import annotations

import json
from datetime import date

from . import governance, store

KB_PREFIX = {"pharmacy": "RX", "insurance": "INS"}


def _role(actor: str) -> dict:
    roles = store.roles()
    if actor not in roles:
        raise PermissionError(f"unknown actor {actor}")
    return roles[actor]


def _require(actor: str, right: str) -> None:
    if right not in _role(actor)["can"]:
        raise PermissionError(f"{actor} lacks the right '{right}'")


def _proposal(pid: int) -> dict:
    rows = store.rows("SELECT * FROM proposals WHERE id=?", (pid,))
    if not rows:
        raise KeyError(f"no proposal {pid}")
    return rows[0]


def _next_unit_id(kb: str) -> str:
    prefix = f"U-{KB_PREFIX[kb]}-"
    nums = [int(r["id"][len(prefix):len(prefix) + 3]) for r in store.rows("SELECT id FROM units WHERE id LIKE ?", (prefix + "%",))
            if r["id"][len(prefix):len(prefix) + 3].isdigit()]
    return f"{prefix}{(max(nums) + 1 if nums else 1):03d}"


def _publish(p: dict, approver: str) -> str:
    payload = json.loads(p["payload_json"])
    kb = payload["knowledge_base"]
    existing = store.rows("SELECT id FROM units WHERE text_hash=? AND status='approved'", (p["text_hash"],))
    if existing:  # publish once: an identical approved unit already exists
        store.execute("UPDATE proposals SET status='duplicate_of_existing' WHERE id=?", (p["id"],))
        store.audit(approver, "publish_skipped_identical", existing[0]["id"], {"proposal": p["id"]})
        return existing[0]["id"]
    uid = _next_unit_id(kb)
    store.load_units([{"id": uid, "title": payload["title"], "type": p["type"], "knowledge_base": kb, "doc_id": p["doc_id"],
                       "line": p["line"], "text": p["text"], "verbatim": bool(p["verbatim"]),
                       "member_facing": bool(p["verbatim"]), "status": "approved", "version": 1,
                       "effective": date.today().isoformat(), "approved_by": approver, "domain": p["domain"]}])
    store.execute("UPDATE proposals SET status='published', decided_by=? WHERE id=?", (approver, p["id"]))
    store.audit(approver, "publish", uid, {"proposal": p["id"], "version": 1, "tier": p["route"]})
    return uid


def review(pid: int, actor: str, decision: str, reason: str | None = None, note: str | None = None,
           edited_text: str | None = None, escalate: bool = False) -> dict:
    """Author review: accept, edit or reject (D-09 reason on edit/reject). Escalation to Legal is allowed;
    a downgrade from Legal never is."""
    _require(actor, "review_proposals")
    governance.validate_reason(decision, reason, note)
    p = _proposal(pid)
    if p["status"] != "pending":
        raise ValueError(f"proposal {pid} is {p['status']}")
    route = "legal" if (escalate or p["route"] == "legal") else "author"
    before = p["text"]
    if decision == "edit":
        if p["verbatim"]:
            raise ValueError("verbatim wording cannot be edited here; change the source document instead")
        if not (edited_text or "").strip():
            raise ValueError("edit needs the new text")
        store.execute("UPDATE proposals SET text=?, text_hash=? WHERE id=?", (edited_text, store.text_hash(edited_text), pid))
    store.execute("UPDATE proposals SET route=?, reason=?, note=?, decided_by=? WHERE id=?", (route, reason, note, actor, pid))
    store.audit(actor, f"review_{decision}", f"proposal:{pid}",
                {"reason": reason, "before": before, "after": edited_text if decision == "edit" else before, "route": route})
    if decision == "reject":
        store.execute("UPDATE proposals SET status='rejected' WHERE id=?", (pid,))
        return {"proposal": pid, "status": "rejected", "reason": reason}
    if route == "legal":
        store.execute("UPDATE proposals SET status='pending_legal' WHERE id=?", (pid,))
        return {"proposal": pid, "status": "pending_legal"}
    uid = _publish(_proposal(pid), actor)
    return {"proposal": pid, "status": "published", "unit_id": uid}


def legal_decide(pid: int, actor: str, approve: bool, reason: str | None = None, note: str | None = None) -> dict:
    _require(actor, "approve_legal")
    p = _proposal(pid)
    if p["status"] != "pending_legal":
        raise ValueError(f"proposal {pid} is {p['status']}, not waiting for Legal")
    if not approve:
        governance.validate_reason("reject", reason, note)
        store.execute("UPDATE proposals SET status='rejected', reason=?, note=?, decided_by=? WHERE id=?", (reason, note, actor, pid))
        store.audit(actor, "legal_reject", f"proposal:{pid}", {"reason": reason})
        return {"proposal": pid, "status": "rejected"}
    uid = _publish(p, actor)
    return {"proposal": pid, "status": "published", "unit_id": uid}


def approve_unit(unit_id: str, actor: str) -> dict:
    """Legal approval of a unit already waiting at the Legal gate (e.g. baseline U-RX-004, E-07)."""
    _require(actor, "approve_legal")
    u = store.rows("SELECT * FROM units WHERE id=?", (unit_id,))
    if not u or u[0]["status"] != "pending_legal":
        raise ValueError(f"{unit_id} is not waiting for Legal")
    today = date.today().isoformat()
    store.execute("UPDATE units SET status='approved', approved_by=?, effective=COALESCE(effective, ?) WHERE id=?",
                  (actor, today, unit_id))
    store.execute("UPDATE unit_versions SET status='approved', approved_by=? WHERE unit_id=? AND version=?",
                  (actor, unit_id, u[0]["version"]))
    store.audit(actor, "publish", unit_id, {"version": u[0]["version"], "tier": "legal"})
    return {"unit_id": unit_id, "status": "approved", "approved_by": actor}


def reasons_summary() -> dict:
    """D-09 ethical rule: aggregate counts per reason only, never per person."""
    out = {r: 0 for r in governance.REJECTION_REASONS}
    for row in store.rows("SELECT reason, COUNT(*) n FROM proposals WHERE reason IS NOT NULL GROUP BY reason"):
        out[row["reason"]] = row["n"]
    return out


# ---------- Access (journey B7): only a human admin changes scope ----------

def scope(role_id: str) -> list[str]:
    granted = [r["knowledge_base"] for r in store.rows(
        "SELECT knowledge_base FROM access_requests WHERE role=? AND status='granted'", (role_id,))]
    return sorted(set(store.roles()[role_id]["reads"]) | set(granted))


def request_access(role_id: str, kb: str) -> dict:
    rid = store.execute("INSERT INTO access_requests (role,knowledge_base,status,created_at) VALUES (?,?,?,?)",
                        (role_id, kb, "pending", store.now()))
    store.audit(role_id, "request_access", kb, {"request": rid, "routed_to": "sam"})
    return {"request": rid, "status": "pending", "routed_to": "sam", "scope_now": scope(role_id)}


def decide_access(request_id: int, actor: str, grant: bool) -> dict:
    _require(actor, "decide_access")
    status = "granted" if grant else "refused"
    store.execute("UPDATE access_requests SET status=?, decided_by=? WHERE id=? AND status='pending'", (status, actor, request_id))
    store.audit(actor, f"access_{status}", f"request:{request_id}")
    return {"request": request_id, "status": status}


# ---------- Conflict of authority (journey B3): human only ----------

def resolve_conflict(escalation_id: int, actor: str, keep: str | None, note: str) -> dict:
    """The Legal approver resolves two approved units that contradict each other.
    keep=<unit id>: that unit stands and the other is withdrawn (it stops being served at once).
    keep=None: not a conflict; both stand, and search stops escalating this pair.
    A note is required either way: the decision must be explainable later."""
    _require(actor, "resolve_conflict")
    rows = store.rows("SELECT * FROM escalations WHERE id=? AND kind='conflict'", (escalation_id,))
    if not rows:
        raise KeyError(f"no conflict escalation {escalation_id}")
    esc = rows[0]
    if esc["status"] != "open":
        raise ValueError(f"escalation {escalation_id} is {esc['status']}")
    if not (note or "").strip():
        raise ValueError("a note is required to resolve a conflict")
    units = json.loads(esc["units_json"])
    if keep is not None and keep not in units:
        raise ValueError(f"keep must be one of {units} or empty (both stand)")
    withdrawn = [u for u in units if keep is not None and u != keep]
    for u in withdrawn:
        store.execute("UPDATE units SET status='withdrawn' WHERE id=?", (u,))
        store.audit(actor, "withdraw_conflicting", u, {"escalation": escalation_id, "kept": keep, "note": note})
    status = "resolved" if keep else "dismissed"
    # Close every open escalation for the same pair (search may have raised it more than once).
    for e in store.rows("SELECT id, units_json FROM escalations WHERE kind='conflict' AND status='open'"):
        if sorted(json.loads(e["units_json"])) == sorted(units):
            store.execute("UPDATE escalations SET status=? WHERE id=?", (status, e["id"]))
    store.audit(actor, f"conflict_{status}", f"escalation:{escalation_id}",
                {"units": units, "kept": keep, "withdrawn": withdrawn, "note": note})
    return {"escalation": escalation_id, "status": status, "kept": keep, "withdrawn": withdrawn}


def dismissed_pairs() -> set[tuple[str, str]]:
    """Pairs the Legal approver ruled are not in conflict; search does not escalate them again."""
    return {tuple(sorted(json.loads(e["units_json"]))) for e in
            store.rows("SELECT units_json FROM escalations WHERE kind='conflict' AND status='dismissed'")}
