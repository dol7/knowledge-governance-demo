"""Step 8 action endpoints the UI calls. Deterministic: no model calls (search/ingest/gaps are covered by live tests)."""
import pytest
from fastapi.testclient import TestClient

from api.main import app

c = TestClient(app)


@pytest.fixture(autouse=True)
def baseline():
    assert c.post("/demo/reset").status_code == 200


def test_reset_states():
    assert c.post("/demo/reset?state=empty").json()["units"] == 0
    assert c.post("/demo/reset").json()["units"] > 0
    assert c.post("/demo/reset?state=other").status_code == 422


def test_roles_and_documents():
    ids = [r["id"] for r in c.get("/roles").json()["roles"]]
    assert {"tasha", "leo", "member_chat", "priya", "dana", "sam"} <= set(ids)
    docs = c.get("/documents").json()
    assert docs and all("lines_json" not in d for d in docs)
    assert c.get(f"/documents/{docs[0]['doc_id']}").json()["lines"]
    assert c.get("/documents/NOPE").status_code == 404


def test_ingest_only_seeded_documents_and_only_authors():
    assert c.post("/ingest", json={"doc_id": "NOPE", "actor": "priya"}).status_code == 404
    assert c.post("/ingest", json={"doc_id": "DOC-RX-001", "actor": "tasha"}).status_code == 403


def test_legal_gate_rights_checked_by_api():
    pending = c.get("/units?status=pending_legal").json()
    assert [u["id"] for u in pending] == ["U-RX-004"]
    assert c.post("/units/U-RX-004/approve", json={"actor": "priya"}).status_code == 403
    assert c.post("/units/U-RX-004/approve", json={"actor": "dana"}).json()["status"] == "approved"


def test_drift_fixture_revision_and_retire():
    flagged = c.post("/demo/fixtures/source_edit_disclaimer").json()["flagged"]
    assert [f["unit_id"] for f in flagged] == ["U-RX-002"]
    assert c.get("/escalations?status=open").json()[0]["assigned_to"] == "dana"
    assert c.post("/units/U-RX-002/approve-revision", json={"actor": "priya"}).status_code == 403
    assert c.post("/units/U-RX-002/approve-revision", json={"actor": "dana"}).json()["version"] == 2
    assert c.post("/units/U-RX-002/retire", json={"actor": "priya", "version": 1}).status_code == 403
    c.post("/units/U-RX-002/retire", json={"actor": "dana", "version": 1})
    assert [v["status"] for v in c.get("/units/U-RX-002/versions").json()] == ["retired", "approved"]


def test_expiry_fixture_withdraws():
    assert c.post("/demo/fixtures/expire_disclaimer").json()["withdrawn"] == ["U-RX-002"]
    assert c.get("/units?status=withdrawn").json()[0]["id"] == "U-RX-002"


def test_conflict_fixture_loads_unit():
    assert c.post("/demo/fixtures/conflict_unit").json()["unit_id"] == "U-RX-090"
    assert any(u["id"] == "U-RX-090" for u in c.get("/units?status=approved").json())
    assert c.post("/demo/fixtures/nope").status_code == 404


def test_access_request_needs_admin():
    rid = c.post("/access/request", json={"role": "tasha", "knowledge_base": "insurance"}).json()["request"]
    assert c.post(f"/access/{rid}/decide", json={"actor": "tasha", "grant": True}).status_code == 403
    assert c.post(f"/access/{rid}/decide", json={"actor": "sam", "grant": True}).json()["status"] == "granted"
    tasha = next(r for r in c.get("/roles").json()["roles"] if r["id"] == "tasha")
    assert tasha["scope"] == ["insurance", "pharmacy"]
    assert c.post("/access/request", json={"role": "tasha", "knowledge_base": "nope"}).status_code == 400


def test_review_needs_reason_on_reject():
    assert c.post("/proposals/999/review", json={"actor": "priya", "decision": "accept"}).status_code == 404
    r = c.post("/proposals/1/review", json={"actor": "priya", "decision": "reject"})
    assert r.status_code == 400  # reason checked before the proposal lookup


def test_audit_reasons_and_judges():
    log = c.get("/audit").json()
    assert log[0]["action"] == "reset" and isinstance(log[0]["detail"], dict)
    assert set(c.get("/reasons").json()) >= {"wrong split", "other"}
    judges = c.get("/eval/judges").json()
    assert judges and all(set(j["current"]) >= {"TPR", "TNR"} for j in judges)
    assert any("T-14" in j["relabelled"] for j in judges)  # the post-hoc relabel is visible, not silent


def _open_conflict():
    """The state search leaves after E-16: the conflicting FAQ is approved and an escalation is open for Dana."""
    c.post("/demo/fixtures/conflict_unit")
    from api import store
    import json
    return store.execute("INSERT INTO escalations (kind,assigned_to,units_json,query,status,created_at) VALUES (?,?,?,?,?,?)",
                         ("conflict", "dana", json.dumps(["U-RX-002", "U-RX-090"]), "do drug prices change", "open", store.now()))


def test_resolve_conflict_is_human_only_and_withdraws_the_loser():
    eid = _open_conflict()
    assert c.post(f"/escalations/{eid}/resolve", json={"actor": "priya", "keep": "U-RX-002", "note": "x"}).status_code == 403
    assert c.post(f"/escalations/{eid}/resolve", json={"actor": "dana", "keep": "U-RX-002", "note": ""}).status_code == 400
    assert c.post(f"/escalations/{eid}/resolve", json={"actor": "dana", "keep": "U-X", "note": "x"}).status_code == 400
    out = c.post(f"/escalations/{eid}/resolve", json={"actor": "dana", "keep": "U-RX-002",
                                                       "note": "prices can change; the FAQ is wrong"}).json()
    assert out == {"escalation": eid, "status": "resolved", "kept": "U-RX-002", "withdrawn": ["U-RX-090"]}
    assert any(u["id"] == "U-RX-090" for u in c.get("/units?status=withdrawn").json())
    assert c.post(f"/escalations/{eid}/resolve", json={"actor": "dana", "keep": None, "note": "x"}).status_code == 400
    assert any(a["action"] == "conflict_resolved" and a["actor"] == "dana" for a in c.get("/audit").json())


def test_dismissed_conflict_is_not_escalated_again():
    from api import workflow
    eid = _open_conflict()
    out = c.post(f"/escalations/{eid}/resolve", json={"actor": "dana", "note": "different subjects"}).json()
    assert out["status"] == "dismissed" and out["withdrawn"] == []
    assert ("U-RX-002", "U-RX-090") in workflow.dismissed_pairs()
