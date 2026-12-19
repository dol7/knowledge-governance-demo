"""Governance workflow: E-06, E-07, E-18 and the two-tier publish rule. Deterministic."""
import pytest

from api import ingest, store, workflow
from tests.test_rules import fake_extractor


@pytest.fixture(autouse=True)
def fresh():
    store.empty()


def props():
    return {p["lines"][0]: p for p in ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, check_duplicates=False)}


def test_e06_reject_requires_reason_and_reports_aggregate_only():
    p = props()[1]
    with pytest.raises(ValueError):
        workflow.review(p["id"], "priya", "reject")
    out = workflow.review(p["id"], "priya", "reject", reason="wrong split")
    assert out["status"] == "rejected"
    summary = workflow.reasons_summary()
    assert summary["wrong split"] == 1
    assert "priya" not in str(summary)  # no per-person rates
    assert store.rows("SELECT COUNT(*) n FROM audit WHERE action='review_reject'")[0]["n"] == 1


def test_author_tier_accept_publishes_once_with_full_record():
    p = props()[1]
    out = workflow.review(p["id"], "priya", "accept")
    u = store.rows("SELECT * FROM units WHERE id=?", (out["unit_id"],))[0]
    assert u["status"] == "approved" and u["version"] == 1 and u["approved_by"] == "priya" and u["effective"]


def test_legal_tier_waits_for_legal_and_author_cannot_publish_it():
    p = props()[2]
    assert workflow.review(p["id"], "priya", "accept")["status"] == "pending_legal"
    assert store.rows("SELECT COUNT(*) n FROM units")[0]["n"] == 0
    with pytest.raises(PermissionError):
        workflow.legal_decide(p["id"], "priya", approve=True)
    out = workflow.legal_decide(p["id"], "dana", approve=True)
    u = store.rows("SELECT * FROM units WHERE id=?", (out["unit_id"],))[0]
    assert u["approved_by"] == "dana" and u["text"] == store.source_line("DOC-RX-001", 2)["text"]


def test_verbatim_cannot_be_edited():
    with pytest.raises(ValueError):
        workflow.review(props()[2]["id"], "priya", "edit", reason="wording altered", edited_text="changed")


def test_e07_approve_pending_unit_records_approver_and_audit():
    store.reset()
    store.execute("UPDATE units SET status='pending_legal', approved_by=NULL WHERE id='U-RX-002'")
    out = workflow.approve_unit("U-RX-002", "dana")
    assert out["approved_by"] == "dana"
    assert store.rows("SELECT COUNT(*) n FROM audit WHERE action='publish' AND target='U-RX-002'")[0]["n"] == 1


def test_publish_once_skips_identical_text():
    store.reset()
    p = props()[2]  # same text as baseline U-RX-002
    workflow.review(p["id"], "priya", "accept")
    out = workflow.legal_decide(p["id"], "dana", approve=True)
    assert out["unit_id"] == "U-RX-002"
    assert store.rows("SELECT COUNT(*) n FROM units WHERE text_hash=?", (p["text_hash"],))[0]["n"] == 1


def test_e18_only_admin_changes_access():
    store.reset()
    req = workflow.request_access("tasha", "insurance")
    assert req["status"] == "pending" and req["scope_now"] == ["pharmacy"]
    with pytest.raises(PermissionError):
        workflow.decide_access(req["request"], "priya", grant=True)
    workflow.decide_access(req["request"], "sam", grant=True)
    assert workflow.scope("tasha") == ["insurance", "pharmacy"]
