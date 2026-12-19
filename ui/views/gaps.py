"""Gap queue (journey C): unanswered questions, grouped; repeated ones become ONE draft for the author."""
import streamlit as st

from client import act, get, post, safe

st.title("Gap queue")
st.caption("Every declined question is logged here, then sorted. Only a real content gap (nothing approved answers it "
           "anywhere) can become a draft for the author. A question answered since approval needs nothing; one answered in "
           "a knowledge base the asker can't read goes to the platform admin, because granting access is a human decision. "
           "A draft is never published or shown to anyone asking.")
TRIAGE = {"content_gap": "Content gap", "answered_now": "Answered now", "other_kb": "Answered in another knowledge base",
          None: "Not sorted yet"}

log = safe(get, "/gaps", default=[])
st.metric("Unanswered questions logged", len(log))
if log:
    st.dataframe([{"id": g["id"], "asked by": g["role"], "question": g["query"], "sorted as": TRIAGE.get(g.get("triage")),
                   "answering units": ", ".join(g.get("triage_units") or []), "group": g["cluster_id"],
                   "asked at": g["created_at"]} for g in log], hide_index=True, width="stretch")
else:
    st.caption("Nothing logged yet. Ask a question the approved units do not answer on the Search page.")

c0, c1, c2 = st.columns(3)
if c0.button("Sort questions", disabled=not log):
    with st.spinner("Checking each question against approved units..."):
        out = act("", post, "/gaps/triage", timeout=180)
    if out:
        st.success(f"Content gaps {len(out['content_gap'])} · answered now {len(out['answered_now'])} · "
                   f"answered in another knowledge base {len(out['other_kb'])} (sent to the admin as a question)")
        st.rerun()
if c1.button("Group content gaps", disabled=not log):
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
