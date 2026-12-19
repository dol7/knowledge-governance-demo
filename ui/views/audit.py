"""Audit log: append-only (the database refuses updates and deletes)."""
import streamlit as st

from client import get, safe

st.title("Audit log")
st.caption("Every action, newest first. The log is append-only: the database refuses any update or delete.")

log = safe(get, "/audit?limit=1000", default=[])
actors = sorted({r["actor"] for r in log})
actions = sorted({r["action"] for r in log})
c1, c2 = st.columns(2)
fa = c1.multiselect("Actor", actors)
fx = c2.multiselect("Action", actions)
rows = [r for r in log if (not fa or r["actor"] in fa) and (not fx or r["action"] in fx)]
st.dataframe([{"time": r["ts"], "actor": r["actor"], "action": r["action"], "target": r["target"],
               "detail": r["detail"]} for r in rows], hide_index=True, use_container_width=True)
