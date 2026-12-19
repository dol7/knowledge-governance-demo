"""Duplicates and drift between a new document and approved units (R-03).

Two stages, because embeddings measure topic, not meaning (measured on the seed data:
reworded disclaimer 0.91, different refill statement 0.81, contradicting statement 0.89):
  1. Gemini embeddings find candidates (cosine >= CANDIDATE_THRESHOLD).
  2. Claude Haiku labels each candidate pair: same statement (drift), different, or contradicts.
Identical text is decided by hash, with no model. Nothing is merged or retired here: pairs wait for a human.
"""
from __future__ import annotations

import difflib
import json
import re
from typing import Literal

import numpy as np
from pydantic import BaseModel

from . import llm, store

CANDIDATE_THRESHOLD = 0.80


class PairLabel(BaseModel):
    label: Literal["same_statement", "different_statement", "contradicts"]
    confidence: float
    rationale: str


PAIR_SYSTEM = """Compare two member-service statements.
- same_statement: they say the same thing; only the wording differs (even if one is slightly more or less complete).
- contradicts: they make incompatible claims about the same subject.
- different_statement: they are about different subjects or rules, even if they share words."""


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def word_diff(old: str, new: str) -> dict:
    a, b = old.split(), new.split()
    removed, added = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes():
        if op in ("replace", "delete"):
            removed.append(" ".join(a[i1:i2]))
        if op in ("replace", "insert"):
            added.append(" ".join(b[j1:j2]))
    return {"removed": removed, "added": added}


def label_pair(a: str, b: str) -> PairLabel:
    return llm.claude_parse(llm.CLASSIFY_MODEL, PAIR_SYSTEM, f"Statement A: {a}\nStatement B: {b}", PairLabel)


def compare_document(doc_id: str) -> list[dict]:
    """Compare every line of doc_id with approved units from OTHER documents. Returns pairs found."""
    lines = store.document(doc_id)["lines"]
    units = store.rows("SELECT id, text, text_hash FROM units WHERE status='approved' AND (doc_id IS NULL OR doc_id != ?)",
                       (doc_id,))
    if not units:
        return []
    pairs: list[dict] = []
    pending: list[tuple[int, str]] = []
    for n, l in sorted(lines.items()):
        same = next((u for u in units if normalize(u["text"]) == normalize(l["text"])), None)
        if same:
            pairs.append({"new_line": n, "existing_unit": same["id"], "label": "identical", "similarity": 1.0,
                          "diff": {"removed": [], "added": []}})
        else:
            pending.append((n, l["text"]))
    if pending:
        vecs = np.array(llm.embed([u["text"] for u in units] + [t for _, t in pending]), dtype=float)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        U, N = vecs[: len(units)], vecs[len(units):]
        for i, (n, text) in enumerate(pending):
            sims = U @ N[i]
            j = int(np.argmax(sims))
            if sims[j] < CANDIDATE_THRESHOLD:
                continue
            verdict = label_pair(units[j]["text"], text)
            if verdict.label == "different_statement":
                continue
            pairs.append({"new_line": n, "existing_unit": units[j]["id"],
                          "label": "drift" if verdict.label == "same_statement" else "conflict",
                          "similarity": round(float(sims[j]), 3), "diff": word_diff(units[j]["text"], text),
                          "rationale": verdict.rationale})
    for p in pairs:
        p["id"] = store.execute(
            "INSERT INTO pairs (new_doc_id,new_line,existing_unit,label,similarity,diff_json,status) VALUES (?,?,?,?,?,?,?)",
            (doc_id, p["new_line"], p["existing_unit"], p["label"], p["similarity"], json.dumps(p["diff"]), "pending"))
    store.audit("system", "dedup", doc_id, {"pairs": [(p["new_line"], p["existing_unit"], p["label"]) for p in pairs]})
    return pairs
