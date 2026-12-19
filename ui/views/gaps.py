"""Gap queue (journey C): unanswered questions, grouped; repeated ones become ONE draft for the author."""
import streamlit as st

from client import act, get, post, safe

st.title("Gap queue")
st.caption("Every declined question is logged here. Repeated questions can be drafted into one proposed unit, which "
           "goes to the author's review queue. A draft is never published or shown to anyone asking.")

log = safe(get, "/gaps", default=[])
st.metric("Unanswered questions logged", len(log))
if log:
    st.dataframe([{k: g[k] for k in ("id", "role", "query", "cluster_id", "created_at")} for g in log],
                 hide_index=True, use_container_width=True)
else:
    st.caption("Nothing logged yet. Ask a question the approved units do not answer on the Search page.")

c1, c2 = st.columns(2)
if c1.button("Group similar questions", disabled=not log):
    with st.spinner("Grouping..."):
        groups = act("", post, "/gaps/cluster", timeout=120)
    for g in groups or []:
        st.markdown(f"- **{g['size']} question(s)**: " + " | ".join(g["questions"]))
if c2.button("Draft units for repeated questions", type="primary", disabled=not log):
    with st.spinner("Claude is drafting..."):
        out = act("", post, "/gaps/propose", timeout=180)
    if out is not None:
        if not out:
            st.info("No question was asked twice or more, so nothing was drafted.")
        for p in out:
            st.success(f"Draft #{p['proposal']} '{p['title']}' added to the Author queue.")
            st.markdown(f"> {p['text']}")
