import streamlit as st

from app_pages.common import banner, get_conn, import_widget, q
from mlsbrand.config import MAX_AGE, MIN_AGE, REFERENCE_DATE, ROSTER_SNAPSHOT_DATE, ROSTER_SNAPSHOT_URL
from mlsbrand.players import update_player

conn = get_conn()
st.title("Roster")
banner(conn)
st.markdown(
    f"Population (provisional): MLS first-team players aged **{MIN_AGE}–{MAX_AGE} inclusive on {REFERENCE_DATE.isoformat()}**, "
    f"from the official club roster profiles static as of **{ROSTER_SNAPSHOT_DATE.isoformat()}** "
    f"([source]({ROSTER_SNAPSHOT_URL})). Off-roster Homegrown players are not first-team and are flagged ineligible. "
    "Verify DOB and transactions through March 1 and keep the supporting URLs. Never use current rosters as historical rosters, "
    "and never guess handles.")

with st.expander("Import historical roster (CSV/XLSX)"):
    import_widget(conn, "players", key="roster")

df = q(conn, "SELECT player_id, full_name, club, roster_category, dob, age_at_reference_date AS age, eligibility_auto, "
             "eligibility_flags, eligibility_decision, eligibility_reason, instagram_handle, handle_verification_status, "
             "handle_verification_source, account_type, membership_start, membership_end, membership_verified_through, "
             "roster_source_url, dob_source_url, transaction_notes FROM players ORDER BY club, full_name")
if df.empty:
    st.info("No players yet. Import a roster file.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Players", len(df))
c2.metric("Auto: eligible", int((df.eligibility_auto == "eligible").sum()))
c3.metric("Auto: needs review", int((df.eligibility_auto == "needs_review").sum()))
c4.metric("Researcher decided", int(df.eligibility_decision.notna().sum()))

flt = st.selectbox("Show", ["All", "Needs review (auto)", "Undecided", "Eligible (decision)", "No verified handle"])
view = df
if flt == "Needs review (auto)":
    view = df[df.eligibility_auto == "needs_review"]
elif flt == "Undecided":
    view = df[df.eligibility_decision.isna()]
elif flt == "Eligible (decision)":
    view = df[df.eligibility_decision == "eligible"]
elif flt == "No verified handle":
    view = df[df.handle_verification_status != "verified"]

editable = ["eligibility_decision", "eligibility_reason", "instagram_handle", "handle_verification_status",
            "handle_verification_source", "account_type", "membership_start", "membership_end", "membership_verified_through"]
st.caption("Editable columns: decision, reason, handle and its verification, account type, membership dates (ISO YYYY-MM-DD). "
           "`eligibility_auto` is a system suggestion only.")
edited = st.data_editor(
    view, hide_index=True, use_container_width=True, key="roster_editor",
    disabled=[c for c in view.columns if c not in editable],
    column_config={
        "eligibility_decision": st.column_config.SelectboxColumn(options=["eligible", "ineligible", "needs_review"]),
        "handle_verification_status": st.column_config.SelectboxColumn(options=["verified", "unverified", "no_public_account", "ambiguous"]),
        "account_type": st.column_config.SelectboxColumn(options=["business", "creator", "personal", "unknown"]),
        "roster_source_url": st.column_config.LinkColumn(), "dob_source_url": st.column_config.LinkColumn(),
        "handle_verification_source": st.column_config.TextColumn(help="URL where the handle was verified"),
    })
if st.button("Save roster edits", type="primary"):
    changed, problems = 0, []
    orig = view.set_index("player_id")
    for _, row in edited.iterrows():
        o = orig.loc[row.player_id]
        diff = {c: row[c] for c in editable if str(row[c]) != str(o[c])}
        if diff:
            errs = update_player(conn, row.player_id, diff)
            if errs:
                problems.append(f"{row.player_id}: " + "; ".join(errs))
            else:
                changed += 1
    for p in problems:
        st.error(p)
    st.success(f"Saved {changed} player(s).")
    if changed:
        st.rerun()
