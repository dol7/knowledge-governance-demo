"""Access (journey B7): only the platform admin changes what a role can read. Search never changes scope."""
import streamlit as st

from client import PEOPLE, act, actor_select, get, post, safe

st.title("Access")
st.caption("An advocate can ask for another knowledge base. Only the platform admin can grant it.")

actor = actor_select("Acting as", "sam", key="access_actor")
roles = safe(get, "/roles", default={"roles": []})
st.dataframe([{"person": PEOPLE.get(r["id"], r["id"]), "can read": ", ".join(r["scope"]) or "nothing",
               "rights": ", ".join(r["can"])} for r in roles["roles"]], hide_index=True, use_container_width=True)

st.subheader("Requests")
reqs = safe(get, "/access", default=[])
if not reqs:
    st.caption("No requests. An advocate can ask from the Search page after a question is not answered.")
for r in reqs:
    with st.container(border=True):
        st.markdown(f"#{r['id']} · {PEOPLE.get(r['role'], r['role'])} asks for **{r['knowledge_base']}** · {r['status']}"
                    + (f" by {r['decided_by']}" if r.get("decided_by") else ""))
        if r["status"] == "pending":
            c1, c2 = st.columns(2)
            if c1.button("Grant", key=f"g_{r['id']}"):
                if act("Granted.", post, f"/access/{r['id']}/decide", {"actor": actor, "grant": True}):
                    st.rerun()
            if c2.button("Refuse", key=f"r_{r['id']}"):
                if act("Refused.", post, f"/access/{r['id']}/decide", {"actor": actor, "grant": False}):
                    st.rerun()
