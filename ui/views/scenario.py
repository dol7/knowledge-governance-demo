"""The brief's scenario as a guided walk-through: one disclaimer, three wordings, one approved unit.
Every step says who decides (AI decides / AI recommends / Human only) and shows the checks it must pass."""
import streamlit as st

from client import PEOPLE, act, get, post, safe, unit_card

TIER_BADGE = {"AI decides": ":blue-badge[AI decides]", "AI recommends": ":violet-badge[AI recommends · human confirms]",
              "Human only": ":orange-badge[Human only · AI hands off]", "Today (illustrative)": ":gray-badge[Today (illustrative)]"}

st.title("Scenario: one disclaimer, three wordings")
st.markdown(
    "The legal pricing disclaimer an advocate must read lives in **three documents with three wordings**. The advocate "
    "reads one, the voice bot cites another, the website shows a third. When Legal revises it, no one can find every "
    "copy. Search \"Rx pricing disclaimer\" today and you get all three, with no way to tell which is current.  \n"
    "**With the platform:** one approved unit, cited, used by every channel, revised in one place.")
st.caption("Made-up documents and people. Live models. Each step runs on the API and must pass its checks, and is tagged "
           "with its step in the Service Design journeys (current journeys, then A author and govern, B find and consume, "
           "C gap to unit, D drift and stale).")

outline = safe(get, "/scenario", default={"steps": [], "great": {}, "next": 0, "results": []})
steps, results = outline["steps"], outline["results"]
nxt = outline["next"]

with st.expander("Who decides what (brief p. 12) and what 'great' looks like (p. 11)"):
    c1, c2 = st.columns(2)
    c1.markdown("- " + TIER_BADGE["AI decides"] + " extract, classify, deduplicate, flag drift; rank, scope, decline, "
                "group unanswered questions\n- " + TIER_BADGE["AI recommends"] + " tags and domain, merge suggestions, "
                "wording updates, units drafted from gaps\n- " + TIER_BADGE["Human only"] + " publish legal content, "
                "retire a version, resolve conflicts, grant access, approve gap units")
    c2.markdown("\n".join(f"- **{k}** {v}" for k, v in outline["great"].items()))

b1, b2, b3 = st.columns([1, 1, 2])
if b1.button("Start over", help="Step 0: documents only, nothing approved"):
    if act("", post, "/scenario/steps/0", timeout=120):
        st.rerun()
if 0 < nxt < len(steps):
    s = steps[nxt]
    label = f"Step {nxt}: " + ("Approve as " + s["actor"] if s["tier"] == "Human only" else "Run") + " →"
    if b2.button(label, type="primary"):
        with st.spinner(s["title"] + "..."):
            if act("", post, f"/scenario/steps/{nxt}", timeout=300):
                st.rerun()
if b3.button("Run the whole scenario", help="All steps from scratch, about a minute, a few cents"):
    with st.spinner("Running all steps with live models..."):
        if act("", post, "/scenario/run", timeout=600):
            st.rerun()

st.progress(min(nxt, len(steps)) / max(len(steps), 1), text=f"{min(nxt, len(steps))} of {len(steps)} steps")


def checks(r: dict) -> None:
    for c in r["checks"]:
        icon = ":green[✔]" if c["passed"] else ":red[✘]"
        st.markdown(f"{icon} {c['name']}" + (f"  \n<small>{c['detail']}</small>" if c["detail"] else ""),
                    unsafe_allow_html=True)


def channel_cols(chs: dict) -> None:
    for col, (who, res) in zip(st.columns(len(chs)), chs.items()):
        with col:
            st.markdown(f"**{PEOPLE.get(who.split(':')[0], who)}**" + (f"  \n_{who.split(': ', 1)[1]}_" if ": " in who else ""))
            if res["units"]:
                for u in res["units"]:
                    unit_card(u, res.get("evidence"))
            else:
                st.info(res.get("message") or "No answer")


def body(r: dict) -> None:
    d = r["data"]
    sid = r["id"]
    if sid == "S00":
        st.dataframe([{"document": h["document"], "used by today": h["used_by_today"], "owner": h["owner"],
                       "doc version": h["doc_version"], "effective": h["effective"], "line": h["line"],
                       "marker": h["marker"], "wording": h["text"]} for h in d["hits"]],
                     hide_index=True, width="stretch")
        st.warning("Which one did Legal approve? Nothing here can say.")
    elif sid == "S01":
        st.dataframe([{"doc": p["doc_id"], "line": p["line"], "title": p["title"], "type": p["type"],
                       "domain (suggested)": p["domain"], "tags (suggested)": ", ".join(p["tags"]),
                       "confidence": p["confidence"], "tier": p["route"], "why": "; ".join(p["routing_reasons"])}
                      for p in d["proposals"]], hide_index=True, width="stretch")
    elif sid == "S02":
        channel_cols({"tasha": d["tasha"]})
    elif sid == "S03":
        st.dataframe(d["decisions"], hide_index=True, width="stretch")
    elif sid == "S04":
        for p in d["pairs"]:
            colour = {"drift": "orange", "identical": "gray", "conflict": "red"}.get(p["label"], "gray")
            st.markdown(f":{colour}-badge[{p['label']}] {p['new_doc_id']} line {p['new_line']} ↔ `{p['existing_unit']}` "
                        f"(similarity {p['similarity']:.2f})")
            if p["diff"].get("removed") or p["diff"].get("added"):
                st.caption(f"approved unit has: {' / '.join(p['diff']['removed']) or '-'}  ·  this copy has: "
                           f"{' / '.join(p['diff']['added']) or '-'}")
    elif sid == "S05":
        for rec in d["recommendations"]:
            st.markdown(f":violet-badge[AI recommends] {rec}")
        st.dataframe(d["decisions"], hide_index=True, width="stretch")
    elif sid in ("S06", "S07"):
        channel_cols(d)
    elif sid == "S08":
        if d.get("triage"):
            st.markdown("**Every logged question, sorted first**")
            st.dataframe(d["triage"], hide_index=True, width="stretch")
        for q in d.get("access_questions", []):
            st.markdown(f":orange-badge[To Sam, admin] {q}")
        for q, res in d["asked"].items():
            st.markdown(f"- _{q}_ → {res['message'] or ', '.join(u['id'] for u in res['units'])}")
        for p in d["proposals"]:
            st.markdown(f":violet-badge[Draft for Priya] **{p['title']}**")
            st.markdown(f"> {p['text']}")
            st.caption("From: " + " | ".join(p["questions"]))
    elif sid == "S09":
        for f in d["flagged"]:
            st.markdown(f":orange-badge[stale] `{f['unit_id']}` · alert to {PEOPLE.get(f['alerted'])} · channels: "
                        f"{', '.join(f['channels'])}")
            st.caption(f"Removed: {' / '.join(f['diff'].get('removed', [])) or '-'} · Added: "
                       f"{' / '.join(f['diff'].get('added', []))}")
        channel_cols(d["channels_now"])
        st.markdown("**Where the old wording still lives** (known from the duplicate check):")
        for c in d["old_copies_outside_the_platform"]:
            st.markdown(f"- {c['new_doc_id']} line {c['new_line']} ({c['label']}): retiring a source of record is "
                        f"human only")
    elif sid == "S10":
        channel_cols(d["channels_now"])
    elif sid == "S12":
        channel_cols({"tasha: before Legal decides": d["before"], "tasha: after Legal decides": d["after"]})
        if d.get("decision"):
            st.markdown(f":orange-badge[Dana decided] kept `{d['decision']['kept']}`, withdrew "
                        f"{', '.join(d['decision']['withdrawn'])}")
    elif sid == "S11":
        st.dataframe(d["versions"], hide_index=True, width="stretch")
        st.dataframe(d["human_decisions"], hide_index=True, width="stretch")


done = {r["n"]: r for r in results}
for i, s in enumerate(steps):
    r = done.get(i)
    status = "" if r is None else (" :green[✔]" if all(c["passed"] for c in r["checks"]) else " :red[✘]")
    with st.expander(f"**{i}. {s['title']}**{status}", expanded=r is not None and i == max(done)):
        st.markdown(f"{TIER_BADGE[s['tier']]} · {s['actor']}" +
                    (f" · shows {', '.join(s['great'])}" if s["great"] else ""))
        st.markdown(f":gray-badge[Service Design: {s['journey']}]")
        if r is None:
            st.caption("Not run yet.")
            continue
        st.markdown(r["summary"])
        left, right = st.columns([3, 2])
        with left:
            body(r)
        with right:
            st.markdown("**Checks**")
            checks(r)

if results:
    st.subheader("Scorecard")
    passed = sum(c["passed"] for r in results for c in r["checks"])
    total = sum(len(r["checks"]) for r in results)
    st.metric("Checks passed", f"{passed} of {total}")
    tiers = {}
    for r in results:
        t = tiers.setdefault(r["tier"], [0, 0])
        t[0] += sum(c["passed"] for c in r["checks"])
        t[1] += len(r["checks"])
    st.dataframe([{"who decides": k, "passed": v[0], "total": v[1]} for k, v in tiers.items()], hide_index=True)
    if len(results) == len(steps):
        st.markdown("**What 'great' looks like (brief p. 11)**")
        for g, text in outline["great"].items():
            rs = [r for r in results if g in r["great"]]
            ok = bool(rs) and all(c["passed"] for r in rs for c in r["checks"])
            st.markdown(f"{':green[✔]' if ok else ':red[✘]'} {text}")
    st.caption("Ranges across three runs are in the Evals page, Scenario tab.")
