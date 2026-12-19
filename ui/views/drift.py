"""Drift (D-04): a source change flags the unit for review; an expired unit is withdrawn; versions are kept."""
import streamlit as st

from client import act, get, post, safe

st.title("Drift")
st.caption("Approved units stay tied to their source line. If the source changes, the old approved text is still "
           "served, marked Under review, until the approver publishes a new version. Expired units stop being served.")

c1, c2, c3 = st.columns(3)
with c1.container(border=True):
    st.markdown("**Case 1: the source document changes**")
    st.caption("Edits line 2 of the pricing script (made-up change) and runs the drift check.")
    if st.button("Change the source line"):
        out = act("", post, "/demo/fixtures/source_edit_disclaimer")
        if out:
            for f in out["flagged"]:
                st.warning(f"{f['unit_id']} flagged; alert sent to {f['alerted']}; channels: {', '.join(f['channels'])}")
            if not out["flagged"]:
                st.info("Nothing new to flag (already flagged or already revised).")
with c2.container(border=True):
    st.markdown("**Case 2: a unit expires**")
    st.caption("Sets an expiry date on the disclaimer and checks as of the day after.")
    if st.button("Expire the disclaimer"):
        out = act("", post, "/demo/fixtures/expire_disclaimer")
        if out:
            st.warning(f"Withdrawn as of {out['as_of']}: {', '.join(out['withdrawn']) or 'nothing'}")
with c3.container(border=True):
    st.markdown("**Case 3: publish the new version**")
    st.caption("Done by the approver on the Approvals page. The old version waits for a person to retire it.")
    if st.button("Run drift check now"):
        out = act("", post, "/drift/check")
        if out is not None:
            st.info(f"{len(out)} unit(s) newly flagged.")

st.subheader("Units")
units = safe(get, "/units", default=[])
st.dataframe([{"id": u["id"], "title": u["title"], "status": u["status"], "version": u["version"],
               "under review": bool(u["under_review"]), "verbatim": bool(u["verbatim"]), "effective": u["effective"],
               "expires": u["expires"], "approved by": u["approved_by"], "channels": ", ".join(u["channels"])}
              for u in units], hide_index=True, use_container_width=True)

uid = st.selectbox("Version history for", [u["id"] for u in units])
if uid:
    st.dataframe(safe(get, f"/units/{uid}/versions", default=[]), hide_index=True, use_container_width=True,
                 column_order=["version", "status", "text", "effective", "approved_by", "text_hash"])
