"""Ingest: document -> proposed units (R-01, R-02, R-15). Nothing is published here.

The model proposes boundaries, type, domain and the legal flag by LINE NUMBER.
Code copies the text from the source lines and hashes it, so verbatim can never be altered.
If the model is unavailable or returns an invalid split, every line becomes its own
proposal with confidence 0, which the fail-safe rule routes to Legal (PRD 3.8: keep drafts,
publish nothing automatically).
"""
from __future__ import annotations

import json
from typing import Callable, Optional

from . import dedup, governance, llm, store, tracing

Extractor = Callable[[str, dict], "llm.Extraction"]


def _fallback(lines: dict[int, dict]) -> llm.Extraction:
    return llm.Extraction(units=[
        llm.ProposedUnit(lines=[n], title=f"Line {n}", type="policy", domain="other", tags=[],
                         legal_or_clinical=False, confidence=0.0)
        for n in sorted(lines)])


def _valid_split(ext: llm.Extraction, lines: dict[int, dict]) -> bool:
    covered = [n for u in ext.units for n in u.lines]
    return sorted(covered) == sorted(lines) and len(covered) == len(set(covered))


def ingest(doc_id: str, actor: str, extractor: Optional[Extractor] = None,
           force_uncertain_line: Optional[int] = None, check_duplicates: bool = True) -> list[dict]:
    """Traced entry point: one trace row per ingest (proposals, routes, pairs, model calls)."""
    with tracing.span("ingest", actor, doc_id) as t:
        created = _ingest(doc_id, actor, extractor, force_uncertain_line, check_duplicates)
        t.outcome = f"{len(created)} proposals"
        t.detail["proposals"] = [{"lines": c["lines"], "type": c["type"], "route": c["route"],
                                  "confidence": c["confidence"], "reasons": c["routing_reasons"],
                                  "pairs": [(p["existing_unit"], p["label"]) for p in c["pairs"]]} for c in created]
        return created


def _ingest(doc_id: str, actor: str, extractor: Optional[Extractor] = None,
            force_uncertain_line: Optional[int] = None, check_duplicates: bool = True) -> list[dict]:
    doc = store.document(doc_id)
    lines: dict[int, dict] = doc["lines"]
    extractor = extractor or llm.extract_units
    note = None
    try:
        ext = extractor(doc["title"], lines)
        if not _valid_split(ext, lines):
            note = "model returned an invalid split; each line proposed separately"
            ext = _fallback(lines)
    except llm.LLMUnavailable as exc:
        note = f"model unavailable ({exc}); each line proposed separately"
        ext = _fallback(lines)

    registered = {r["text_hash"] for r in store.rows(
        "SELECT text_hash FROM units WHERE verbatim=1 AND status='approved'")}
    created = []
    for u in ext.units:
        text = " ".join(lines[n]["text"] for n in u.lines)  # copied by code, never by the model
        h = store.text_hash(text)
        marker = next((lines[n]["marker"] for n in u.lines if lines[n].get("marker")), None)
        confidence = 0.0 if force_uncertain_line in u.lines else u.confidence
        verbatim = bool(marker and "verbatim" in marker.lower()) or u.type == "verbatim"
        route, reasons = governance.route(marker=marker, text_hash=h, registered_verbatim_hashes=registered,
                                          legal_or_clinical=u.legal_or_clinical, confidence=confidence,
                                          domain=u.domain)
        pid = store.execute(
            "INSERT INTO proposals (kind,doc_id,line,text,text_hash,type,verbatim,domain,tags_json,confidence,route,"
            "routing_reasons_json,status,payload_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("unit", doc_id, u.lines[0], text, h, "verbatim" if verbatim else u.type, int(verbatim), u.domain,
             json.dumps(u.tags), confidence, route, json.dumps(reasons), "pending",
             json.dumps({"lines": u.lines, "title": u.title, "knowledge_base": doc["knowledge_base"]}), store.now()))
        created.append({"id": pid, "lines": u.lines, "title": u.title, "type": "verbatim" if verbatim else u.type,
                        "domain": u.domain, "tags": u.tags, "confidence": confidence, "route": route,
                        "routing_reasons": reasons, "text": text, "text_hash": h,
                        "source_hash": store.text_hash(text)})
    try:
        pairs = dedup.compare_document(doc_id) if check_duplicates else []
    except llm.LLMUnavailable as exc:
        pairs, note = [], (note or "") + f" duplicate check unavailable ({exc})"
    by_line = {p["new_line"]: p for p in pairs}
    for c in created:
        c["pairs"] = [by_line[n] for n in c["lines"] if n in by_line]
    store.audit(actor, "ingest", doc_id, {"proposals": [c["id"] for c in created], "pairs": len(pairs), "note": note})
    return created
