"""Retrieval over APPROVED, IN-SCOPE, IN-DATE units only (R-07, R-08).

Scope is applied in SQL before any scoring, so out-of-scope content can never be ranked.
Scores blend a keyword-overlap score (after synonym expansion; absolute, so a weak match stays weak
even in a one-unit knowledge base, where BM25's IDF goes negative) with Gemini embedding similarity.
If embeddings are unavailable, retrieval runs keyword-only and says so.
"""
from __future__ import annotations

import re
from datetime import date

import numpy as np

from . import llm, store, workflow

W_KEYWORD, W_VECTOR = 0.4, 0.6
_emb_cache: dict[str, np.ndarray] = {}

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an the of to for in on and or is are do does i my me we you your it this that what which how can "
           "with be at by from as must should get".split())


def synonyms() -> dict[str, str]:
    return store.load_json("synonyms.json")["synonyms"]


def expand(query: str) -> str:
    q = query.lower()
    for k, v in sorted(synonyms().items(), key=lambda kv: -len(kv[0])):
        q = re.sub(rf"\b{re.escape(k)}\b", v, q)
    return q


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def keyword_overlap(query_tokens: list[str], unit_tokens: list[str]) -> float:
    q = set(query_tokens)
    return len(q & set(unit_tokens)) / len(q) if q else 0.0


def candidates(role_id: str, as_of: str | None = None) -> list[dict]:
    """The ONLY units a role may see: approved, in its knowledge bases, not expired; member channel: member-facing only."""
    role = store.roles()[role_id]
    kbs = workflow.scope(role_id)
    if not kbs:
        return []
    today = as_of or date.today().isoformat()
    sql = (f"SELECT * FROM units WHERE status='approved' AND knowledge_base IN ({','.join('?' * len(kbs))}) "
           "AND (expires IS NULL OR expires >= ?)")
    params: list = [*kbs, today]
    if role.get("member_facing_only"):
        sql += " AND member_facing=1"
    return store.rows(sql, tuple(params))


def _vec(text: str, key: str) -> np.ndarray:
    if key not in _emb_cache:
        v = np.array(llm.embed([text])[0], dtype=float)
        _emb_cache[key] = v / np.linalg.norm(v)
    return _emb_cache[key]


def _unit_vecs(units: list[dict]) -> np.ndarray:
    missing = [u for u in units if u["text_hash"] not in _emb_cache]
    if missing:
        vs = llm.embed([f"{u['title']}. {u['text']}" for u in missing])
        for u, v in zip(missing, vs):
            v = np.array(v, dtype=float)
            _emb_cache[u["text_hash"]] = v / np.linalg.norm(v)
    return np.array([_emb_cache[u["text_hash"]] for u in units])


def score(query: str, units: list[dict]) -> tuple[list[dict], bool]:
    """Return units with keyword, vector and blended scores, best first; and whether vectors were used."""
    if not units:
        return [], True
    q = expand(query)
    qt = tokens(q)
    kw = np.array([keyword_overlap(qt, tokens(f"{u['title']} {u['text']}")) for u in units], dtype=float)
    used_vectors = True
    try:
        vec = _unit_vecs(units) @ _vec(q, f"q::{q}")
    except llm.LLMUnavailable:
        vec, used_vectors = np.zeros(len(units)), False
    blended = W_KEYWORD * kw + W_VECTOR * vec if used_vectors else kw
    out = [dict(u, keyword=round(float(k), 3), vector=round(float(v), 3), score=round(float(b), 3))
           for u, k, v, b in zip(units, kw, vec, blended)]
    return sorted(out, key=lambda u: -u["score"]), used_vectors
