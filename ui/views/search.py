"""Search (journey B): role switch, answers with citations, evidence label and badges; one decline message."""
import streamlit as st

from client import PEOPLE, act, get, post, safe, unit_card

st.title("Search")
st.caption("Answers come only from approved units in the asker's knowledge bases, shown word for word with the "
           "citation. If nothing approved answers, the search says so and logs the question for the knowledge team.")

SEARCHERS = ["tasha", "leo", "member_chat"]


def show(res: dict) -> None:
    if res["outcome"] in ("answer", "composed"):
        if res.get("intro"):
            st.markdown(res["intro"])
            st.caption(f"Intro written by: {res.get('intro_source')}")
        for u in res["units"]:
            unit_card(u, res.get("evidence"))
        if res.get("evidence") == "partial":
            st.warning("Partial evidence: these approved units answer part of the question only.")
    else:
        st.info(res["message"])
        st.markdown(f"**Next step:** {res['next_step']}")
        if res.get("escalated_to"):
            st.warning(f"Two approved units conflict ({', '.join(res['conflicting_units'])}); "
                       f"sent to {PEOPLE[res['escalated_to']]}.")
        if res["outcome"] == "refuse":
            st.caption(f"Your knowledge bases: {', '.join(res.get('scope', [])) or 'none'}")
    with st.expander("How this answer was found (plan, iterations, checks)"):
        st.markdown(f"**Plan:** searched only {', '.join(res.get('scope') or []) or 'no'} knowledge base(s), "
                    "approved and in-date units only, then ranked by keyword and meaning.")
        if res.get("query_expanded"):
            st.markdown(f"**Iterations:** plan terms spelled out as _{res['query_expanded']}_.")
        if res.get("scored"):
            st.markdown("**Top units considered:** " + ", ".join(f"`{i}` {s:.2f}" for i, s in res["scored"]))
        if res.get("checks"):
            st.markdown("**Checks:** " + " · ".join(f"{':green[✔]' if v else ':red[✘]'} {k}" for k, v in res["checks"].items()))
        if res.get("why"):
            st.markdown(f"**Why no answer:** {res['why']}")
        if res.get("intro_source"):
            st.caption(f"Intro: {res['intro_source']}; support check: {res.get('support_check')}")


c1, c2 = st.columns([1, 2])
role = c1.radio("Asking as", SEARCHERS, format_func=PEOPLE.get, key="search_role")
roles = safe(get, "/roles", default={"roles": []})
scope = next((r["scope"] for r in roles["roles"] if r["id"] == role), [])
c1.caption(f"Can read: {', '.join(scope) or 'nothing'}")

dataset = safe(get, "/eval/dataset", default=[])
samples = [""] + [d["question"] for d in dataset if d.get("role") == role]
pick = c2.selectbox("Sample questions from the made-up search log (optional)", samples, key=f"sample_{role}")
query = c2.text_input("Question", value=pick, key=f"q_{role}_{pick}")
use_date = c2.checkbox("Search as of a date (to show expiry)")
as_of = c2.date_input("As of", key="as_of").isoformat() if use_date else None
compare = c2.checkbox("Also show what the other channel would get (advocate vs member chat)")

if c2.button("Search", type="primary", disabled=not query.strip()):
    with st.spinner("Searching approved units..."):
        if compare:
            others = ["tasha", "member_chat"] if role in ("tasha", "member_chat") else [role, "member_chat"]
            res = act("", post, "/search/channels", {"query": query, "roles": others, "as_of": as_of}, timeout=180)
            if res:
                for col, (r, out) in zip(st.columns(len(res)), res.items()):
                    with col:
                        st.subheader(PEOPLE[r])
                        show(out)
        else:
            res = act("", post, "/search", {"role": role, "query": query, "as_of": as_of}, timeout=120)
            if res:
                show(res)
                if res["outcome"] in ("no_answer", "refuse") and role != "member_chat":
                    st.session_state["offer_access"] = True

if st.session_state.get("offer_access"):
    with st.expander("Need another knowledge base? Ask the platform admin"):
        kbs = [k for k in roles.get("knowledge_bases", {}) if k not in scope]
        if kbs:
            kb = st.selectbox("Knowledge base", kbs)
            if st.button("Request access"):
                act("Request sent to Sam (Platform admin). Your access does not change until Sam decides.",
                    post, "/access/request", {"role": role, "knowledge_base": kb})
        else:
            st.caption("You can already read every knowledge base.")
