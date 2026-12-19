"""Member chat: the member-facing channel. Same search rules; only member-facing approved units can be shown."""
import streamlit as st

from client import ApiError, post

st.title("Member chat")
st.caption("The member-facing channel. It reads the pharmacy knowledge base, member-facing units only, and shows "
           "approved wording exactly. It never writes its own answer.")

if "chat" not in st.session_state:
    st.session_state.chat = []
if st.button("Clear chat"):
    st.session_state.chat = []


def render(msg: dict) -> None:
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.markdown(msg["text"])
            return
        res = msg["res"]
        if res["outcome"] in ("answer", "composed"):
            if res.get("intro"):
                st.markdown(res["intro"])
            for u in res["units"]:
                st.markdown(f"> {u['text']}")
                badge = f" · {u['badge']}" if u.get("badge") else ""
                st.caption(f"{u['citation']['source']} · version {u['version']} · effective {u['effective']}{badge}")
        else:
            st.markdown(res["message"])
            st.caption("A member advocate can help with this question.")


for m in st.session_state.chat:
    render(m)

if q := st.chat_input("Ask about your pharmacy benefits"):
    st.session_state.chat.append({"role": "user", "text": q})
    render(st.session_state.chat[-1])
    try:
        res = post("/search", {"role": "member_chat", "query": q}, timeout=120)
    except ApiError as exc:
        st.error(str(exc))
    else:
        st.session_state.chat.append({"role": "assistant", "res": res})
        render(st.session_state.chat[-1])
