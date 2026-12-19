"""Author (journey A): ingest a seeded document, then accept, edit or reject each proposed unit with a reason."""
import streamlit as st

from client import PEOPLE, REASONS, act, actor_select, get, post, safe

st.title("Author")
st.caption("Claude proposes units from a source document. The text is copied from the document by code, never "
           "written by the model. Nothing is published until a person decides. Legal wording goes to Legal.")

actor = actor_select("Acting as", "priya", key="author_actor")

docs = safe(get, "/documents", default=[])
left, right = st.columns([2, 3])
with left:
    st.subheader("Source documents")
    doc_id = st.selectbox("Document", [d["doc_id"] for d in docs],
                          format_func=lambda i: next(f"{d['title']} ({i}, v{d['version']})" for d in docs if d["doc_id"] == i))
    if doc_id:
        doc = safe(get, f"/documents/{doc_id}", default={"lines": {}})
        for n, line in sorted(doc["lines"].items(), key=lambda kv: int(kv[0])):
            marker = f":red-badge[{line['marker']}] " if line.get("marker") else ""
            st.markdown(f"`{n}` {marker}{line['text']}")
        if st.button("Propose units from this document", type="primary"):
            with st.spinner("Claude is proposing units and checking for duplicates..."):
                out = act("", post, "/ingest", {"doc_id": doc_id, "actor": actor}, timeout=300)
            if out is not None:
                st.success(f"{len(out)} proposals added to the queue.")

with right:
    st.subheader("Review queue")
    props = [p for p in safe(get, "/proposals?status=pending", default=[]) if p["kind"] in ("unit", "gap_unit")]
    pairs = safe(get, "/pairs", default=[])
    if not props:
        st.caption("No proposals waiting. Propose units from a document, or draft from the gap queue.")
    for p in props:
        with st.container(border=True):
            route = ":red-badge[Legal tier]" if p["route"] == "legal" else ":blue-badge[Author tier]"
            src = f"{p['doc_id']} line {p['line']}" if p["doc_id"] else "drafted from unanswered questions"
            st.markdown(f"**#{p['id']} {p['payload'].get('title', '')}** · {p['type']} · {route}")
            st.markdown(f"> {p['text']}")
            conf = f"confidence {p['confidence']:.2f} · " if p["confidence"] is not None else ""
            st.caption(f"{src} · {conf}why this tier: {'; '.join(p['routing_reasons'] or [])}")
            if p["kind"] == "gap_unit":
                st.caption("Questions behind it: " + " | ".join(p["payload"].get("questions", [])))
            for pr in [x for x in pairs if x["new_doc_id"] == p["doc_id"] and x["new_line"] == p["line"]]:
                st.warning(f"Possible {pr['label']} of approved unit {pr['existing_unit']} "
                           f"(similarity {pr['similarity']:.2f})")
                if pr.get("diff"):
                    st.caption(f"Removed: {' '.join(pr['diff'].get('removed', []))} · "
                               f"Added: {' '.join(pr['diff'].get('added', []))}")
            with st.form(f"review_{p['id']}"):
                decision = st.radio("Decision", ["accept", "edit", "reject"], horizontal=True)
                edited = st.text_area("New text (edit only; verbatim wording cannot be edited here)", value=p["text"],
                                      disabled=bool(p["verbatim"]))
                reason = st.selectbox("Reason (needed to edit or reject)", [None] + REASONS)
                note = st.text_input("Note (needed when the reason is 'other')")
                escalate = st.checkbox("Send to Legal instead", disabled=p["route"] == "legal")
                if st.form_submit_button("Submit"):
                    out = act("", post, f"/proposals/{p['id']}/review",
                              {"actor": actor, "decision": decision, "reason": reason, "note": note or None,
                               "edited_text": edited if decision == "edit" else None, "escalate": escalate})
                    if out:
                        st.success(f"Proposal #{p['id']}: {out['status']}" +
                                   (f" as {out['unit_id']}" if out.get("unit_id") else ""))
                        st.rerun()

    st.subheader("Reasons given so far")
    st.caption("Counted per reason only, never per person.")
    st.bar_chart(safe(get, "/reasons", default={}), horizontal=True)
