"""Deterministic rule tests: no model calls. Model quality is measured separately by the golden-set run."""

import pytest


from api import governance, ingest, llm, store  # noqa: E402


def fake_extractor(title, lines):
    """Stands in for the model so the rules can be tested alone: a correct split of DOC-RX-001."""
    return llm.Extraction(units=[
        llm.ProposedUnit(lines=[1], title="Greeting", type="procedure", domain="call_handling", tags=["opening"],
                         legal_or_clinical=False, confidence=0.97),
        llm.ProposedUnit(lines=[2], title="Pricing disclaimer", type="verbatim", domain="pricing", tags=["disclaimer"],
                         legal_or_clinical=True, confidence=0.98),
        llm.ProposedUnit(lines=[3], title="Price-change notice", type="policy", domain="pricing", tags=["pricing"],
                         legal_or_clinical=False, confidence=0.95),  # the trap: model misses the legal flag
        llm.ProposedUnit(lines=[4], title="Closing", type="verbatim", domain="call_handling", tags=["closing"],
                         legal_or_clinical=True, confidence=0.98),
    ])


@pytest.fixture(autouse=True)
def empty_store():
    store.empty()


def by_line(props):
    return {p["lines"][0]: p for p in props}


def test_verbatim_copied_byte_exact_from_source():
    props = by_line(ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, check_duplicates=False))
    for n in (2, 4):
        assert props[n]["text"] == store.source_line("DOC-RX-001", n)["text"]
        assert props[n]["text_hash"] == store.text_hash(store.source_line("DOC-RX-001", n)["text"])


def test_e02_unmarked_legal_line_still_routed_to_legal_by_domain():
    p = by_line(ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, check_duplicates=False))[3]
    assert p["route"] == "legal"
    assert any("pricing" in r for r in p["routing_reasons"])


def test_e03_uncertain_tier_defaults_to_legal():
    p = by_line(ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, force_uncertain_line=1, check_duplicates=False))[1]
    assert p["route"] == "legal"
    assert any("uncertain" in r for r in p["routing_reasons"])


def test_greeting_goes_to_author_when_nothing_triggers():
    assert by_line(ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, check_duplicates=False))[1]["route"] == "author"


def test_nothing_published_on_ingest():
    ingest.ingest("DOC-RX-001", "priya", extractor=fake_extractor, check_duplicates=False)
    assert store.rows("SELECT COUNT(*) n FROM units")[0]["n"] == 0


def test_model_failure_fails_safe_to_legal():
    def broken(title, lines):
        raise llm.LLMUnavailable("down")
    props = ingest.ingest("DOC-RX-001", "priya", extractor=broken, check_duplicates=False)
    assert len(props) == 4 and all(p["route"] == "legal" for p in props)


def test_invalid_split_fails_safe():
    def bad(title, lines):
        return llm.Extraction(units=[llm.ProposedUnit(lines=[1, 2], title="x", type="policy", domain="other",
                                                      tags=[], legal_or_clinical=False, confidence=0.99)])
    props = ingest.ingest("DOC-RX-001", "priya", extractor=bad, check_duplicates=False)
    assert len(props) == 4 and all(p["route"] == "legal" for p in props)


def test_author_cannot_downgrade_legal():
    assert governance.can_change_route("legal", "author") is False
    assert governance.can_change_route("author", "legal") is True


def test_e06_reject_needs_reason_from_fixed_list():
    with pytest.raises(ValueError):
        governance.validate_reason("reject", None, None)
    with pytest.raises(ValueError):
        governance.validate_reason("reject", "other", "")
    governance.validate_reason("reject", "wrong split", None)
    governance.validate_reason("accept", None, None)


def test_audit_log_is_append_only():
    store.audit("priya", "test", "x")
    with pytest.raises(Exception):
        store.execute("DELETE FROM audit")
    with pytest.raises(Exception):
        store.execute("UPDATE audit SET actor='someone'")


def test_baseline_units_text_matches_source():
    store.reset()
    for u in store.rows("SELECT * FROM units WHERE doc_id IS NOT NULL"):
        src = store.source_line(u["doc_id"], u["line"])["text"]
        assert u["text"] == src and u["text_hash"] == store.text_hash(src)
