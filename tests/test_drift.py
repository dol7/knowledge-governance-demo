"""D-04 drift cases (E-21 to E-23 state changes). Deterministic: no model calls."""
import json

import pytest

from api import drift, store

FIX = json.loads((store.SEED / "fixtures.json").read_text())


@pytest.fixture(autouse=True)
def baseline():
    store.reset()


def edit_source():
    f = FIX["source_edit_disclaimer"]
    store.set_source_line(f["doc_id"], f["line"], f["new_text"])


def unit(uid):
    return store.rows("SELECT * FROM units WHERE id=?", (uid,))[0]


def test_e21_case1_flag_keeps_old_version_and_alerts_legal():
    before = unit("U-RX-002")
    edit_source()
    flagged = drift.check_sources()
    u = unit("U-RX-002")
    assert [f["unit_id"] for f in flagged] == ["U-RX-002"]
    assert u["under_review"] == 1 and u["version"] == 1
    assert u["text"] == before["text"] and u["text_hash"] == before["text_hash"]  # old approved text still served
    assert flagged[0]["alerted"] == "dana"
    assert "preferred pharmacy." in " ".join(flagged[0]["diff"]["added"])
    assert set(flagged[0]["channels"]) == {"tasha", "member_chat"}


def test_e22_case2_expired_unit_is_withdrawn():
    f = FIX["expire_disclaimer"]
    store.execute("UPDATE units SET expires=? WHERE id=?", (f["expires"], f["unit_id"]))
    assert drift.apply_expiry(as_of=f["as_of"]) == ["U-RX-002"]
    assert unit("U-RX-002")["status"] == "withdrawn"


def test_e23_case3_new_version_published_old_waits_for_human():
    edit_source()
    drift.check_sources()
    with pytest.raises(PermissionError):
        drift.approve_revision("U-RX-002", "priya")  # legal wording needs the Legal approver
    out = drift.approve_revision("U-RX-002", "dana")
    u = unit("U-RX-002")
    assert out["version"] == 2 and u["version"] == 2 and u["under_review"] == 0
    assert u["text"] == store.source_line("DOC-RX-001", 2)["text"]
    old = store.rows("SELECT status FROM unit_versions WHERE unit_id='U-RX-002' AND version=1")[0]
    assert old["status"] == "pending_retirement"  # never auto-retired
    with pytest.raises(PermissionError):
        drift.retire_version("U-RX-002", 1, "priya")
    drift.retire_version("U-RX-002", 1, "dana")
    assert store.rows("SELECT status FROM unit_versions WHERE unit_id='U-RX-002' AND version=1")[0]["status"] == "retired"
