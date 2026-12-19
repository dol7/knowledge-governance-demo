"""E-04, E-05 with the real models (Gemini embeddings + Claude Haiku pair labels)."""
from api import dedup, store
from tests.conftest import live


@live
def test_e04_e05_regional_copy():
    store.reset()
    pairs = {p["new_line"]: p for p in dedup.compare_document("DOC-RX-002")}
    assert pairs[1]["existing_unit"] == "U-RX-001" and pairs[1]["label"] == "identical"      # E-04 identical
    assert pairs[2]["existing_unit"] == "U-RX-002" and pairs[2]["label"] == "drift"          # E-04 drift
    assert pairs[2]["diff"]["removed"] and pairs[2]["diff"]["added"]
    assert 3 not in pairs                                                                     # E-05 not a duplicate
    assert store.rows("SELECT COUNT(*) n FROM units WHERE status IN ('retired','merged')")[0]["n"] == 0
