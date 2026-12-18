import os

import streamlit as st

from app_pages.common import banner, get_conn, import_widget, q
from mlsbrand.collection import CollectionBlocked, run_business_discovery
from mlsbrand.config import env_flag
from mlsbrand.db import db_is_synthetic
from mlsbrand.providers.business_discovery import (BusinessDiscoveryClient, BusinessDiscoveryConfig, ConfigError,
                                                   live_gate_problems)

conn = get_conn()
st.title("Collect")
banner(conn)

provider = st.radio("Approved provider", [
    "CSV/XLSX import (authorized file, no token needed)",
    "Vendor export (e.g. Atlas Lab / Brandwatch) via column mapping",
    "Meta Business Discovery API (live — disabled until approved)",
    "Meta Content Library (secure environment only)",
])

if provider.startswith("CSV"):
    import_widget(conn, "posts", key="posts_csv")
elif provider.startswith("Vendor"):
    st.markdown("Map the columns of an **authorized** vendor export. No vendor API is assumed. Inspect a representative sample "
                "export first; confirm account coverage and whether post-level likes/comments are present.")
    import_widget(conn, "posts", key="posts_vendor", provider_default="vendor:UNSPECIFIED", allow_mapping_file=True)
elif provider.startswith("Meta Content Library"):
    st.markdown("Raw Content Library API data **cannot be exported** from Meta's Secure Research Environment. "
                "Only approved outputs or explicitly authorized UI downloads may enter this app — use the vendor mapping "
                "importer for those. See `docs/meta_content_library_workflow.md`.")
else:
    st.markdown("Official Graph API `business_discovery` only — professional (Business/Creator) target accounts, "
                "researcher-authorized professional IG account linked to a Facebook Page, Meta app and token. "
                "Posts are filtered to the window **locally**; pagination follows cursors only.")
    try:
        cfg = BusinessDiscoveryConfig.from_env()
        st.success(f"Configuration found: IG user {cfg.ig_user_id[:4]}…, API {cfg.api_version}, token present (hidden).")
    except ConfigError as exc:
        cfg = None
        st.warning(f"Not configured: {exc}")
    st.caption(f"LIVE_COLLECTION_ENABLED = {env_flag('LIVE_COLLECTION_ENABLED')}")
    approval = st.text_input("IRB / approval reference (e.g. protocol number)")
    confirm = st.checkbox("I confirm the supervisor has approved this collection, ethics clearance is in place, "
                          "and the data permissions cover these accounts and fields.")
    players = q(conn, "SELECT player_id, full_name, instagram_handle, account_type FROM players "
                      "WHERE handle_verification_status='verified' AND eligibility_decision='eligible' ORDER BY full_name")
    sel = st.multiselect("Players (verified handle and researcher decision = eligible)", players.player_id.tolist(),
                         format_func=lambda p: f"{p} — @{players.set_index('player_id').loc[p, 'instagram_handle']}",
                         max_selections=10)
    max_pages = st.number_input("Max pages per account (bound)", 1, 200, 40)
    problems = live_gate_problems(confirm, approval)
    if db_is_synthetic(conn):
        problems.append("switch to the Study database — live data never goes into the synthetic demo")
    if not sel:
        problems.append("select at least one player")
    for p in problems:
        st.error(f"Blocked: {p}")
    if st.button("Start bounded collection", disabled=bool(problems), type="primary"):
        cfg.max_pages = int(max_pages)
        try:
            out = run_business_discovery(conn, BusinessDiscoveryClient(cfg), sel, approval, confirm,
                                         store_captions=env_flag("STORE_CAPTIONS", True))
            st.success(f"Run {out['run_id']}: {out['status']} — {out['requests']} requests")
            st.code("\n".join(out["log"]) or "(no log lines)")
        except CollectionBlocked as exc:
            st.error(str(exc))

st.subheader("Run status and coverage")
runs = q(conn, "SELECT run_id, provider, status, started_at_utc, finished_at_utc, api_version, fields_omitted, notes "
               "FROM collection_runs ORDER BY started_at_utc DESC")
if runs.empty:
    st.caption("No API collection runs yet.")
else:
    st.dataframe(runs, hide_index=True, use_container_width=True)
    st.dataframe(q(conn, "SELECT * FROM run_accounts ORDER BY run_id, handle"), hide_index=True, use_container_width=True)
st.subheader("Import batches")
st.dataframe(q(conn, "SELECT import_id, entity, provider, file_name, substr(file_sha256,1,12) AS sha256_prefix, ingested_at_utc, "
                     "row_count, rows_committed, rows_rejected, authorization_note FROM import_batches ORDER BY ingested_at_utc DESC"),
             hide_index=True, use_container_width=True)
