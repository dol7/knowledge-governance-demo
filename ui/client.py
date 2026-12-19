"""Thin API client for the UI. The UI holds no rules: every decision and every rights check happens in the API.
A refused action (403 / 400) is shown to the user exactly as the API worded it."""
from __future__ import annotations

import os

import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")

PEOPLE = {
    "tasha": "Tasha, Pharmacy advocate",
    "leo": "Leo, Insurance advocate",
    "member_chat": "Member chat channel",
    "priya": "Priya, Author (Knowledge Ops)",
    "dana": "Dana, Legal approver",
    "sam": "Sam, Platform admin",
}
REASONS = ["wrong split", "wrong type", "not the same statement", "wrong tier", "wording altered", "other"]


class ApiError(Exception):
    pass


def call(method: str, path: str, timeout: int = 120, **kw):
    try:
        r = requests.request(method, f"{API_URL}{path}", timeout=timeout, **kw)
    except requests.RequestException as exc:
        raise ApiError(f"API not reachable at {API_URL}: {exc}") from exc
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ApiError(f"Refused by the API ({r.status_code}): {detail}")
    return r.json() if "json" in r.headers.get("content-type", "") else r.text


def get(path: str, **kw):
    return call("GET", path, **kw)


def post(path: str, body: dict | None = None, **kw):
    return call("POST", path, json=body or {}, **kw)


def act(label: str, fn, *args, **kw):
    """Run an API action and show the result or the API's refusal. Returns the result or None."""
    try:
        out = fn(*args, **kw)
    except ApiError as exc:
        st.error(str(exc))
        return None
    if label:
        st.success(label)
    return out


def safe(fn, *args, default=None, **kw):
    try:
        return fn(*args, **kw)
    except ApiError as exc:
        st.error(str(exc))
        return default


def actor_select(label: str, default: str, key: str) -> str:
    """Who is acting. Any person can be picked, so the demo can show the API refusing a person without the right."""
    ids = list(PEOPLE)
    return st.selectbox(label, ids, index=ids.index(default), format_func=PEOPLE.get, key=key)


def unit_card(u: dict, evidence: str | None = None) -> None:
    """One served unit: exact text, then the citation the asker can check (unit, version, source, date, approver)."""
    with st.container(border=True):
        head = f"**{u['title']}** · `{u['id']}` v{u['version']}"
        if u.get("badge"):
            head += f"  :orange-badge[{u['badge']}]"
        if u.get("verbatim"):
            head += "  :red-badge[Read word for word]"
        if evidence:
            colour = {"strong": "green", "partial": "orange"}.get(evidence, "gray")
            head += f"  :{colour}-badge[Evidence: {evidence}]"
        st.markdown(head)
        st.markdown(f"> {u['text']}")
        cite = u.get("citation", {})
        st.caption(f"Source: {cite.get('source', 'n/a')} · Effective {u.get('effective') or 'n/a'} · "
                   f"Approved by {u.get('approved_by') or 'n/a'} · Shown in: {', '.join(u.get('channels', []))}")
