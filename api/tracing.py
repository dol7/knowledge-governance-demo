"""Traces in SQLite (no third-party tracing service).

One trace per search or ingest: who asked, what was asked, what retrieval scored, which units the evidence
check chose, the outcome, the cited units, latency, and every model call (purpose, model, ms, tokens, ok).
Traces live in their own file so "Reset demo" (which rebuilds the knowledge store) does not erase them.
Traces hold made-up demo data only; production would apply the PHI and retention policy (PRD 5.4 SET list).
"""
from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACE_DB_PATH = Path(os.environ.get("KH_TRACE_DB_PATH", ROOT / "data" / "traces.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, run_id TEXT, kind TEXT,
  actor TEXT, input TEXT, outcome TEXT, cited_json TEXT, detail_json TEXT, latency_ms INTEGER,
  llm_calls INTEGER, input_tokens INTEGER, output_tokens INTEGER, calls_json TEXT, error TEXT);
"""

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_current: contextvars.ContextVar["Trace | None"] = contextvars.ContextVar("kh_trace", default=None)
_run_id: contextvars.ContextVar[str] = contextvars.ContextVar("kh_run_id", default="demo")


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            TRACE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(TRACE_DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
        return _conn


class Trace:
    def __init__(self, kind: str, actor: str, input_text: str):
        self.kind, self.actor, self.input = kind, actor, input_text
        self.t0 = time.perf_counter()
        self.outcome: str | None = None
        self.cited: list[str] = []
        self.detail: dict = {}
        self.calls: list[dict] = []
        self.error: str | None = None


def current() -> Trace | None:
    return _current.get()


def record_call(purpose: str, model: str, ms: int, input_tokens: int = 0, output_tokens: int = 0,
                ok: bool = True, note: str | None = None) -> None:
    """Called by every model wrapper; a no-op outside a trace."""
    t = _current.get()
    if t is not None:
        t.calls.append({"purpose": purpose, "model": model, "ms": ms, "in": input_tokens, "out": output_tokens,
                        "ok": ok, **({"note": note} if note else {})})


@contextmanager
def run(run_id: str):
    """Tag every trace started inside this block with run_id (eval runs; default 'demo')."""
    token = _run_id.set(run_id)
    try:
        yield
    finally:
        _run_id.reset(token)


@contextmanager
def span(kind: str, actor: str, input_text: str):
    t = Trace(kind, actor, input_text)
    token = _current.set(t)
    try:
        yield t
    except Exception as exc:
        t.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        _current.reset(token)
        _save(t)


def _save(t: Trace) -> None:
    ms = int((time.perf_counter() - t.t0) * 1000)
    with _lock:
        conn().execute(
            "INSERT INTO traces (ts,run_id,kind,actor,input,outcome,cited_json,detail_json,latency_ms,llm_calls,"
            "input_tokens,output_tokens,calls_json,error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), _run_id.get(), t.kind, t.actor, t.input,
             t.outcome, json.dumps(t.cited), json.dumps(t.detail, default=str), ms, len(t.calls),
             sum(c["in"] for c in t.calls), sum(c["out"] for c in t.calls), json.dumps(t.calls), t.error))
        conn().commit()


def rows(sql: str = "SELECT * FROM traces ORDER BY id DESC LIMIT 200", params: tuple = ()) -> list[dict]:
    out = []
    for r in conn().execute(sql, params).fetchall():
        d = dict(r)
        for k in ("cited_json", "detail_json", "calls_json"):
            if d.get(k):
                d[k[:-5]] = json.loads(d.pop(k))
        out.append(d)
    return out


def clear() -> None:
    with _lock:
        conn().execute("DELETE FROM traces")
        conn().commit()
