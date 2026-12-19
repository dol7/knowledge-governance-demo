"""Approvals: the Legal gate (D-03), pending revisions from drift (D-04), conflicts, and version retirement."""
import streamlit as st

from client import REASONS, act, actor_select, get, post, safe

st.title("Approvals")
st.caption("Legal-tier wording is published only by the Legal approver. Pick another person to see the API refuse.")

actor = actor_select("Acting as", "dana", key="approvals_actor")
tabs = st.tabs(["Legal queue", "Revisions from source changes", "Conflicts and alerts", "Versions to retire"])

with tabs[0]:
    props = safe(get, "/proposals?status=pending_legal", default=[])
    units = safe(get, "/units?status=pending_legal", default=[])
    if not props and not units:
        st.caption("Nothing waiting for Legal.")
    for u in units:
        with st.container(border=True):
            st.markdown(f"**{u['title']}** · `{u['id']}` v{u['version']} · waiting at the Legal gate")
            st.markdown(f"> {u['text']}")
            if st.button("Approve", key=f"au_{u['id']}"):
                if act("Approved and published.", post, f"/units/{u['id']}/approve", {"actor": actor}):
                    st.rerun()
    for p in props:
        with st.container(border=True):
            st.markdown(f"**#{p['id']} {p['payload'].get('title', '')}** · {p['type']} · from {p['doc_id']} line {p['line']}")
            st.markdown(f"> {p['text']}")
            st.caption("Why Legal: " + "; ".join(p["routing_reasons"] or []))
            c1, c2 = st.columns(2)
            if c1.button("Approve", key=f"ap_{p['id']}"):
                out = act("", post, f"/proposals/{p['id']}/legal", {"actor": actor, "approve": True})
                if out:
                    st.success(f"Published as {out['unit_id']}")
                    st.rerun()
            with c2.popover("Reject"):
                reason = st.selectbox("Reason", REASONS, key=f"rr_{p['id']}")
                note = st.text_input("Note", key=f"rn_{p['id']}")
                if st.button("Confirm reject", key=f"rj_{p['id']}"):
                    if act("Rejected.", post, f"/proposals/{p['id']}/legal",
                           {"actor": actor, "approve": False, "reason": reason, "note": note or None}):
                        st.rerun()

with tabs[1]:
    revs = [u for u in safe(get, "/units", default=[]) if u["under_review"]]
    fixes = {p["payload"]["unit_id"]: p for p in safe(get, "/proposals?status=pending", default=[]) if p["kind"] == "drift_fix"}
    if not revs:
        st.caption("No source changes waiting. Load one on the Drift page.")
    for u in revs:
        with st.container(border=True):
            st.markdown(f"**{u['title']}** · `{u['id']}` v{u['version']} :orange-badge[Under review]")
            st.caption("Still served now (old approved text):")
            st.markdown(f"> {u['text']}")
            st.caption("Proposed from the changed source:")
            st.markdown(f"> {u['pending_text']}")
            diff = fixes.get(u["id"], {}).get("payload", {}).get("diff", {})
            if diff:
                st.caption(f"Removed: {' '.join(diff.get('removed', [])) or 'nothing'} · "
                           f"Added: {' '.join(diff.get('added', []))}")
            st.caption(f"Channels affected: {', '.join(u['channels'])}")
            if st.button("Publish as new version", key=f"rv_{u['id']}"):
                out = act("", post, f"/units/{u['id']}/approve-revision", {"actor": actor})
                if out:
                    st.success(f"{u['id']} is now v{out['version']}. The old version waits for a person to retire it.")
                    st.rerun()

with tabs[2]:
    esc = safe(get, "/escalations", default=[])
    if not esc:
        st.caption("No conflicts or alerts.")
    units_by_id = {u["id"]: u for u in safe(get, "/units", default=[])}
    for e in esc:
        if e["kind"] == "conflict" and e["status"] == "open":
            with st.container(border=True):
                st.markdown(f":red-badge[Conflict of authority] #{e['id']} · raised by the question _{e['query']}_")
                st.caption("Two approved units contradict each other. Search declines this question until you decide. "
                           "Human only: the AI never picks a winner.")
                pair = e["units"] or []
                for col, uid in zip(st.columns(len(pair) or 1), pair):
                    u = units_by_id.get(uid, {})
                    col.markdown(f"**{u.get('title', uid)}** · `{uid}` v{u.get('version', '?')}")
                    col.markdown(f"> {u.get('text', '')}")
                    col.caption(f"Approved by {u.get('approved_by')} · effective {u.get('effective')}")
                options = [None] + pair
                keep = st.radio("Decision", options, key=f"keep_{e['id']}", format_func=lambda x, p=pair:
                                "Not a conflict: both stand" if x is None else
                                f"Keep {x}, withdraw {', '.join(y for y in p if y != x)}")
                note = st.text_input("Note (required)", key=f"cn_{e['id']}")
                if st.button("Resolve", key=f"res_{e['id']}", type="primary"):
                    out = act("", post, f"/escalations/{e['id']}/resolve", {"actor": actor, "keep": keep, "note": note})
                    if out:
                        st.success(f"{out['status'].capitalize()}. Withdrawn: {', '.join(out['withdrawn']) or 'none'}.")
                        st.rerun()
        else:
            st.markdown(f"- **{e['kind']}** · to {e['assigned_to']} · units {', '.join(e['units'] or [])} · "
                        f"{e['status']}" + (f" · {e['query']}" if e.get("query") else ""))

with tabs[3]:
    units = safe(get, "/units", default=[])
    found = False
    for u in units:
        for v in safe(get, f"/units/{u['id']}/versions", default=[]):
            if v["status"] == "pending_retirement":
                found = True
                with st.container(border=True):
                    st.markdown(f"`{u['id']}` v{v['version']} · replaced, waiting to be retired")
                    st.markdown(f"> {v['text']}")
                    if st.button("Retire this version", key=f"rt_{u['id']}_{v['version']}"):
                        if act("Retired.", post, f"/units/{u['id']}/retire", {"actor": actor, "version": v["version"]}):
                            st.rerun()
    if not found:
        st.caption("No versions waiting. Old versions are never retired automatically.")
