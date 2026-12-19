"""Knowledge Hub UI: a thin client. It holds no rules; it only calls the API (API_URL)."""
import streamlit as st

from client import API_URL, ApiError, get

st.set_page_config(page_title="Knowledge Hub", layout="wide")

pages = {
    "Story": [
        st.Page("views/scenario.py", title="Scenario", icon=":material/play_circle:", default=True),
    ],
    "Use": [
        st.Page("views/search.py", title="Search", icon=":material/search:"),
        st.Page("views/member_chat.py", title="Member chat", icon=":material/chat:"),
    ],
    "Govern": [
        st.Page("views/author.py", title="Author", icon=":material/edit_note:"),
        st.Page("views/approvals.py", title="Approvals", icon=":material/gavel:"),
        st.Page("views/gaps.py", title="Gap queue", icon=":material/help:"),
        st.Page("views/drift.py", title="Drift", icon=":material/sync_problem:"),
        st.Page("views/access.py", title="Access", icon=":material/key:"),
    ],
    "Check": [
        st.Page("views/evals.py", title="Evals", icon=":material/fact_check:"),
        st.Page("views/audit.py", title="Audit log", icon=":material/history:"),
        st.Page("views/demo.py", title="Reset demo", icon=":material/restart_alt:"),
    ],
}

with st.sidebar:
    st.markdown("### Knowledge Hub")
    st.caption("Governed knowledge and search prototype. All people and data are made up.")
    try:
        get("/health", timeout=60)
        st.caption(f":green[●] API connected")
    except ApiError as exc:
        st.caption(f":red[●] {exc}")
    st.caption(f"API docs: {API_URL}/docs")

st.navigation(pages).run()
