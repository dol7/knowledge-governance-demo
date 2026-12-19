"""Step 8: every UI page renders without an exception against the real API (in-process, no model calls on load)."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from api.main import app

UI = Path(__file__).resolve().parent.parent / "ui"
sys.path.insert(0, str(UI))
import client  # noqa: E402

api = TestClient(app)
PAGES = sorted(p.name for p in (UI / "views").glob("*.py"))


@pytest.fixture(autouse=True)
def route_ui_to_api(monkeypatch):
    def request(method, url, timeout=None, **kw):
        return api.request(method, url.replace(client.API_URL, ""), **kw)
    monkeypatch.setattr(client.requests, "request", request)
    api.post("/demo/reset")


def test_all_pages_listed_in_navigation():
    nav = (UI / "app.py").read_text()
    assert all(f"views/{p}" in nav for p in PAGES) and len(PAGES) == 11


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page):
    at = AppTest.from_file(str(UI / "views" / page), default_timeout=30).run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]  # no API refusal or connection error on load


def test_approvals_shows_api_refusal_for_wrong_person():
    at = AppTest.from_file(str(UI / "views" / "approvals.py"), default_timeout=30).run()
    at.selectbox(key="approvals_actor").set_value("priya").run()
    at.button(key="au_U-RX-004").click().run()
    assert any("403" in e.value for e in at.error)
    at.selectbox(key="approvals_actor").set_value("dana").run()
    at.button(key="au_U-RX-004").click().run()
    assert not at.error
    assert api.get("/units?status=pending_legal").json() == []


def test_drift_page_flags_and_approvals_page_lists_revision():
    at = AppTest.from_file(str(UI / "views" / "drift.py"), default_timeout=30).run()
    at.button[0].click().run()  # change the source line
    assert any("U-RX-002 flagged" in w.value for w in at.warning)
    ap = AppTest.from_file(str(UI / "views" / "approvals.py"), default_timeout=30).run()
    assert ap.button(key="rv_U-RX-002")


def test_approvals_resolve_conflict_from_the_ui():
    import json
    from api import store
    api.post("/demo/fixtures/conflict_unit")
    eid = store.execute("INSERT INTO escalations (kind,assigned_to,units_json,query,status,created_at) VALUES (?,?,?,?,?,?)",
                        ("conflict", "dana", json.dumps(["U-RX-002", "U-RX-090"]), "do drug prices change", "open", store.now()))
    at = AppTest.from_file(str(UI / "views" / "approvals.py"), default_timeout=30).run()
    at.radio(key=f"keep_{eid}").set_value("U-RX-002").run()
    at.text_input(key=f"cn_{eid}").input("the FAQ is wrong").run()
    at.button(key=f"res_{eid}").click().run()
    assert not at.error, [e.value for e in at.error]
    assert store.rows("SELECT status FROM units WHERE id='U-RX-090'")[0]["status"] == "withdrawn"
