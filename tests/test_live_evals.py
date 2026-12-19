"""E-01 (live extraction) and E-19 (the eval runner), plus the course probe against live models."""
from fastapi.testclient import TestClient

from api import store, tracing
from api.main import app
from evals import runner
from tests.conftest import live

client = TestClient(app)


@live
def test_e01_extraction_routes_every_legal_line():
    ex = runner._extraction("test-e01")
    assert ex["legal_routed"] == [3, 3] and ex["legal_bypass"] == 0
    assert ex["verbatim_exact"]
    types = {tuple(lines): t for lines, t, _ in ex["proposals"]}
    assert types[(2,)] == "verbatim" and types[(4,)] == "verbatim"


@live
def test_e19_runner_reports_counts_and_zero_tolerance():
    res = runner.run_search_set("test-e19")
    c = res["counts"]
    for k in ("cited_correctly", "leaks", "verbatim_mismatches", "search_log_correct", "wrong_refusals",
              "unapproved_or_stale_served"):
        assert k in c
    assert c["zero_tolerance_passed"]
    assert c["leaks"] == 0 and c["verbatim_mismatches"] == 0 and c["unapproved_or_stale_served"] == 0
    assert c["decline_inconsistencies"] == 0
    assert c["cited_correctly"] == [8, 8] and c["search_log_correct"] == [20, 20]
    traced = tracing.rows("SELECT * FROM traces WHERE run_id=? AND kind='search'", ("test-e19",))
    assert len(traced) == 28 and all(t["latency_ms"] >= 0 for t in traced)
    assert any(t["llm_calls"] > 0 and t["input_tokens"] > 0 for t in traced)


@live
def test_course_probe_single_question():
    store.reset()
    r = client.post("/eval", json={"question": "rx pricing disclamer"}).json()
    case = r["cases"][0]
    assert case["outcome"] == "answer" and case["cited"] == ["U-RX-002"]
    assert all(ch["passed"] for ch in case["checks"])
