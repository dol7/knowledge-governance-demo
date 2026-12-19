"""Reset demo: rebuild the store from the made-up seed data, and load the named demo fixtures."""
import streamlit as st

from client import act, post

st.title("Reset demo")
st.caption("Rebuilds everything from the made-up seed data. Traces and eval results are kept.")

c1, c2 = st.columns(2)
with c1.container(border=True):
    st.markdown("**Baseline**: the seeded approved units, one unit waiting for Legal.")
    if st.button("Reset to baseline", type="primary"):
        out = act("", post, "/demo/reset?state=baseline")
        if out:
            st.success(f"Reset. {out['units']} units loaded.")
            st.session_state.pop("chat", None)
with c2.container(border=True):
    st.markdown("**Empty**: documents only, no units. Start the author journey from nothing.")
    if st.button("Reset to empty"):
        out = act("", post, "/demo/reset?state=empty")
        if out:
            st.success("Reset. No units; ingest a document on the Author page.")
            st.session_state.pop("chat", None)

st.subheader("Demo fixtures")
st.caption("Loaded only when you press the button, never at start.")
if st.button("Add a conflicting approved unit (pricing FAQ that contradicts the disclaimer)"):
    out = act("", post, "/demo/fixtures/conflict_unit")
    if out:
        st.success(f"{out['unit_id']} added. Now search 'do drug prices change during the plan year' as Tasha: the search "
                   "declines and sends the conflict to Legal.")
st.caption("Source-change and expiry fixtures are on the Drift page.")
