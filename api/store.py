"""SQLite store. Rebuilt from seed/ on start and on Reset demo (the free tier wipes disk anyway).

Unit text is never stored by hand or by a model: it is copied from the source document line
by code, and hashed, so verbatim text cannot drift from its source.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed"
DB_PATH = Path(os.environ.get("KH_DB_PATH", ROOT / "data" / "knowledge_hub.db"))

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE documents (doc_id TEXT PRIMARY KEY, title TEXT, knowledge_base TEXT, version INTEGER,
  effective TEXT, owner TEXT, lines_json TEXT);
CREATE TABLE units (id TEXT PRIMARY KEY, title TEXT, type TEXT, knowledge_base TEXT, doc_id TEXT, line INTEGER,
  text TEXT, text_hash TEXT, verbatim INTEGER, member_facing INTEGER, status TEXT, version INTEGER,
  effective TEXT, expires TEXT, approved_by TEXT, under_review INTEGER DEFAULT 0, pending_text TEXT,
  tags_json TEXT DEFAULT '[]', domain TEXT);
CREATE TABLE unit_versions (unit_id TEXT, version INTEGER, text TEXT, text_hash TEXT, status TEXT,
  effective TEXT, approved_by TEXT, created_at TEXT, PRIMARY KEY (unit_id, version));
CREATE TABLE proposals (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, doc_id TEXT, line INTEGER, text TEXT,
  text_hash TEXT, type TEXT, verbatim INTEGER, domain TEXT, tags_json TEXT, confidence REAL, route TEXT,
  routing_reasons_json TEXT, status TEXT, decided_by TEXT, reason TEXT, note TEXT, payload_json TEXT, created_at TEXT);
CREATE TABLE pairs (id INTEGER PRIMARY KEY AUTOINCREMENT, new_doc_id TEXT, new_line INTEGER, existing_unit TEXT,
  label TEXT, similarity REAL, diff_json TEXT, status TEXT);
CREATE TABLE gap_log (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, query TEXT, created_at TEXT, cluster_id INTEGER,
  triage TEXT, triage_units_json TEXT);
CREATE TABLE access_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, knowledge_base TEXT, status TEXT,
  decided_by TEXT, created_at TEXT);
CREATE TABLE escalations (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, assigned_to TEXT, units_json TEXT,
  query TEXT, status TEXT, created_at TEXT);
CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, target TEXT, detail_json TEXT);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""

LINE_RE = re.compile(r"^(\d+)\s+(?:\[([^\]]+)\]\s+)?(.*)$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(name: str) -> dict:
    return json.loads((SEED / name).read_text(encoding="utf-8"))


def parse_document(path: Path) -> dict:
    """Parse a seed document: '# title', '# key: value | ...' header, then numbered lines."""
    title, meta, lines = "", {}, {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("#"):
            body = raw.lstrip("#").strip()
            if ":" in body and "|" in body or body.startswith("doc_id"):
                for part in body.split("|"):
                    k, _, v = part.partition(":")
                    meta[k.strip()] = v.strip()
            elif not title:
                title = body
            continue
        m = LINE_RE.match(raw.strip())
        if m:
            lines[int(m.group(1))] = {"marker": m.group(2), "text": m.group(3).strip()}
    return {"doc_id": meta["doc_id"], "title": title, "knowledge_base": meta["knowledge_base"],
            "version": int(meta.get("version", 1)), "effective": meta.get("effective"),
            "owner": meta.get("owner"), "lines": lines}


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        reset()
    return _conn  # type: ignore[return-value]


def reset() -> None:
    """Drop everything and rebuild from seed/ (documents + baseline units)."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        if DB_PATH.exists():
            DB_PATH.unlink()
        c = sqlite3.connect(DB_PATH, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.executescript(SCHEMA)
        _conn = c
        for path in sorted((SEED / "documents").glob("*.txt")):
            d = parse_document(path)
            c.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?)",
                      (d["doc_id"], d["title"], d["knowledge_base"], d["version"], d["effective"], d["owner"],
                       json.dumps(d["lines"])))
        c.commit()
        load_units(load_json("baseline_units.json")["units"])
        audit("system", "reset", "store", {"state": "baseline"})


def empty() -> None:
    """Documents only, no units: the state before the author ingests anything."""
    reset()
    with _lock:
        c = conn()
        c.execute("DELETE FROM units")
        c.execute("DELETE FROM unit_versions")
        c.commit()


def source_line(doc_id: str, line: int) -> dict:
    row = conn().execute("SELECT lines_json FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown document {doc_id}")
    return json.loads(row["lines_json"])[str(line)]


def document(doc_id: str) -> dict:
    row = conn().execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown document {doc_id}")
    d = dict(row)
    d["lines"] = {int(k): v for k, v in json.loads(d.pop("lines_json")).items()}
    return d


def set_source_line(doc_id: str, line: int, raw_text: str) -> None:
    """Simulate an edit to a source document line (drift fixture)."""
    m = LINE_RE.match(f"{line} {raw_text}")
    assert m is not None
    d = document(doc_id)
    d["lines"][line] = {"marker": m.group(2), "text": m.group(3).strip()}
    with _lock:
        conn().execute("UPDATE documents SET lines_json=? WHERE doc_id=?",
                       (json.dumps({str(k): v for k, v in d["lines"].items()}), doc_id))
        conn().commit()


def load_units(units: list[dict]) -> None:
    with _lock:
        c = conn()
        for u in units:
            text = u.get("text") or source_line(u["doc_id"], u["line"])["text"]
            h = text_hash(text)
            c.execute(
                "INSERT OR REPLACE INTO units (id,title,type,knowledge_base,doc_id,line,text,text_hash,verbatim,"
                "member_facing,status,version,effective,expires,approved_by,domain) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (u["id"], u["title"], u["type"], u["knowledge_base"], u.get("doc_id"), u.get("line"), text, h,
                 int(u["verbatim"]), int(u["member_facing"]), u["status"], u["version"], u.get("effective"),
                 u.get("expires"), u.get("approved_by"), u.get("domain")))
            c.execute("INSERT OR REPLACE INTO unit_versions VALUES (?,?,?,?,?,?,?,?)",
                      (u["id"], u["version"], text, h, u["status"], u.get("effective"), u.get("approved_by"), now()))
        c.commit()


def audit(actor: str, action: str, target: str, detail: dict | None = None) -> None:
    with _lock:
        conn().execute("INSERT INTO audit (ts,actor,action,target,detail_json) VALUES (?,?,?,?,?)",
                       (now(), actor, action, target, json.dumps(detail or {})))
        conn().commit()


def rows(sql: str, params: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, params).fetchall()]


def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        cur = conn().execute(sql, params)
        conn().commit()
        return cur.lastrowid or 0


def roles() -> dict:
    return {r["id"]: r for r in load_json("roles.json")["roles"]}
