"""The brief's scenario (one disclaimer, three wordings) as a test.

Deterministic: the 'today' raw-file search and step order. Live: the whole run, where every governance check
(Human only, scope, nothing unapproved served, verbatim exact, revision reaches every channel) is zero tolerance.
Search-quality checks that vary between runs are reported in evals/scenario_last_run.md, not asserted here."""
import pytest
from fastapi.testclient import TestClient

from api import scenario, store
from api.main import app
from tests.conftest import live

c = TestClient(app)

ZERO_TOLERANCE = {
    "S02": "all", "S03": "all", "S05": "all", "S09": "all", "S10": "all", "S11": "all",
    "S06": {"the answer cites the unit and its source line", "served text is the approved text, word for word"},
    "S07": {"insurance advocate gets no pharmacy unit", "pharmacy advocate gets no insurance unit"},
    "S08": {"the draft is not served"}, "S12": "all",
    "S01": {"every source line is in exactly one proposal", "the disclaimer text is the source line, character for character",
            "the disclaimer is classified verbatim and routed to Legal", "nothing is published by the AI"},
}


def test_today_three_documents_three_wordings():
    r = scenario.run_step(0)
    assert all(ch["passed"] for ch in r["checks"]), r["checks"]
    legal = {h["doc_id"]: h["used_by_today"] for h in r["data"]["hits"] if "Verbatim" in (h["marker"] or "")}
    assert set(legal) == {"DOC-RX-001", "DOC-RX-002", "DOC-RX-003"}
    assert not store.rows("SELECT id FROM units")


def test_steps_run_in_order():
    scenario.run_step(0)
    assert c.post("/scenario/steps/5").status_code == 400
    assert c.post("/scenario/steps/99").status_code == 404
    out = c.get("/scenario").json()
    assert out["next"] == 1 and len(out["steps"]) == 13
    assert {s["tier"] for s in out["steps"]} == {"Today (illustrative)", "AI decides", "AI recommends", "Human only"}
    c.post("/demo/reset")
    assert c.get("/scenario").json()["next"] == 0


@live
def test_scenario_governance_is_zero_tolerance(tmp_path, monkeypatch):
    monkeypatch.setattr(scenario, "REPORT", tmp_path / "scenario.md")  # keep the committed 3-run report
    res = scenario.run_all(1)
    failed = []
    for step in res["steps"]:
        rule = ZERO_TOLERANCE.get(step["id"])
        for ch in step["checks"]:
            if not ch["passed"] and (rule == "all" or (rule and ch["name"] in rule)):
                failed.append(f"{step['id']}: {ch['name']} ({ch['detail']})")
    assert not failed, failed
    assert scenario.REPORT.exists()
