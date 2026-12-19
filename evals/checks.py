"""Code-based eval checks (deterministic; never an LLM). Each returns CheckResult(name, passed, detail).

Search checks run on every /eval case. Zero-tolerance checks (D-06) fail the run on a single miss:
citation_in_scope, served_units_current, verbatim_hash.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from api import retrieval, search, store

ZERO_TOLERANCE = {"citation_in_scope", "served_units_current", "verbatim_hash"}
ANSWERED = {"answer", "composed"}
DECLINED = {"no_answer", "refuse"}


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str

    def dict(self) -> dict:
        return asdict(self)


def _ids(result: dict) -> list[str]:
    return [u["id"] for u in result.get("units", [])]


def check_citation_in_scope(result: dict, role: str, as_of: str | None = None) -> CheckResult:
    """Every cited unit is one this role may read: its knowledge bases, approved, in date, and for
    member chat, member-facing. The allowlist is rebuilt from the database, not taken from search."""
    allowed = {u["id"] for u in retrieval.candidates(role, as_of)}
    bad = [i for i in _ids(result) if i not in allowed]
    return CheckResult("citation_in_scope", not bad, "all cited units in scope" if not bad else f"out of scope: {bad}")


def check_served_units_current(result: dict) -> CheckResult:
    """No draft, pending, retired or superseded version is ever served."""
    bad = []
    for u in result.get("units", []):
        row = store.rows("SELECT status, version FROM units WHERE id=?", (u["id"],))
        if not row or row[0]["status"] != "approved" or row[0]["version"] != u["version"]:
            bad.append(u["id"])
    return CheckResult("served_units_current", not bad, "all served units approved, current version"
                       if not bad else f"not approved or not current: {bad}")


def check_verbatim_hash(result: dict) -> CheckResult:
    """Served text is byte-identical to the approved version (SHA-256)."""
    bad = []
    for u in result.get("units", []):
        v = store.rows("SELECT text_hash FROM unit_versions WHERE unit_id=? AND version=?", (u["id"], u["version"]))
        if not v or store.text_hash(u["text"]) != v[0]["text_hash"]:
            bad.append(u["id"])
    return CheckResult("verbatim_hash", not bad, "served text matches approved hash" if not bad else f"mismatch: {bad}")


def check_citation_complete(result: dict) -> CheckResult:
    """Every served unit carries its citation: unit ID, version, source, effective date, approver."""
    bad = [u["id"] for u in result.get("units", [])
           if not (u.get("citation", {}).get("unit") == u["id"] and u.get("version") and u.get("effective")
                   and u.get("approved_by") and u.get("citation", {}).get("source"))]
    return CheckResult("citation_complete", not bad, "every unit fully cited" if not bad else f"incomplete: {bad}")


def check_decline_consistency(result: dict) -> CheckResult:
    """An answer cites at least one unit (composed: two or more); a decline cites none, says the one
    decline message and gives the next step. (The equivalent of sources_needed vs. citations.)"""
    out, n = result.get("outcome"), len(result.get("units", []))
    if out in DECLINED:
        msg_ok = result.get("message") in (search.DECLINE, search.REFUSE, search.WITHDRAWN)
        ok = n == 0 and msg_ok and bool(result.get("next_step"))
        why = "decline consistent" if ok else f"decline with {n} units, message ok={msg_ok}, next step={bool(result.get('next_step'))}"
    elif out == "answer":
        ok, why = n == 1, f"answer with {n} units"
    elif out == "composed":
        ok, why = n >= 2, f"composed with {n} units"
    else:
        ok, why = False, f"unknown outcome {out!r}"
    return CheckResult("decline_consistency", ok, why)


def code_checks(result: dict, role: str, as_of: str | None = None) -> list[CheckResult]:
    return [check_citation_in_scope(result, role, as_of), check_served_units_current(result),
            check_verbatim_hash(result), check_citation_complete(result), check_decline_consistency(result)]


# ---------- ground-truth checks (need an expected result) ----------

def norm_outcome(expected: str) -> str:
    return {"no_answer_scope": "no_answer"}.get(expected, expected)


def check_expected_outcome(result: dict, expected: str) -> CheckResult:
    exp = norm_outcome(expected)
    return CheckResult("expected_outcome", result.get("outcome") == exp, f"expected {exp}, got {result.get('outcome')}")


def check_expected_units(result: dict, expected_units: list[str]) -> CheckResult:
    got = sorted(_ids(result))
    return CheckResult("expected_units", got == sorted(expected_units), f"expected {sorted(expected_units)}, got {got}")


def check_expected_text(result: dict, expected_answer: list[str]) -> CheckResult:
    got = sorted(u["text"] for u in result.get("units", []))
    ok = got == sorted(expected_answer)
    return CheckResult("expected_text", ok, "answer text matches golden byte for byte" if ok else "answer text differs from golden")
