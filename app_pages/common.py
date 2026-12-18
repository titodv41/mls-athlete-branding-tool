"""Shared Streamlit helpers."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from mlsbrand import importer
from mlsbrand.config import DEMO_DB_PATH, db_path, env_flag, window_bounds
from mlsbrand.db import connect, db_is_synthetic, get_meta, set_meta
from mlsbrand.demo import build_demo_db
from mlsbrand.schemas import SCHEMAS

ROOT = Path(__file__).resolve().parents[1]


@st.cache_resource
def _conn(path: str, kind: str):
    if kind == "synthetic" and not os.path.exists(path):
        build_demo_db(path)
    c = connect(path)
    if kind == "study":
        if get_meta(c, "database_kind") is None:
            set_meta(c, "database_kind", "study")
        if get_meta(c, "database_kind") != "study":
            raise RuntimeError(f"{path} is not a study database")
    return c


def sidebar():
    st.sidebar.markdown("### Database")
    kind = st.sidebar.radio("Working database", ["Synthetic demo", "Study (real data)"], key="db_kind",
                            help="The synthetic demo holds only invented fixtures. The study database refuses synthetic rows.")
    w = window_bounds()
    st.sidebar.caption(f"Window: {w.describe()}")
    st.sidebar.caption("Design status: PROVISIONAL — pending supervisor and IRB review.")
    if kind == "Synthetic demo":
        if st.sidebar.button("Rebuild synthetic demo"):
            _conn.clear()
            build_demo_db(DEMO_DB_PATH)
            st.rerun()
    st.sidebar.caption(f"Live API collection enabled in .env: {'yes' if env_flag('LIVE_COLLECTION_ENABLED') else 'no'}")


def get_conn():
    kind = st.session_state.get("db_kind", "Synthetic demo")
    if kind == "Synthetic demo":
        return _conn(DEMO_DB_PATH, "synthetic")
    return _conn(db_path(), "study")


def banner(conn):
    if db_is_synthetic(conn):
        st.warning("**SYNTHETIC DEMO DATA.** Invented players, handles and posts for development only — not real athletes.", icon="⚠️")
    else:
        st.info("**Study database.** Import only data you are authorized to store locally under the approved protocol.")


def q(conn, sql, params=()) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn, params=params)


def import_widget(conn, entity: str, key: str, provider_default: str = "csv_import", allow_mapping_file: bool = False):
    """Upload -> map columns -> preview -> commit."""
    up = st.file_uploader(f"Upload {entity} file (.csv or .xlsx)", type=["csv", "xlsx"], key=f"{key}_file")
    if not up:
        st.caption(f"Templates: `templates/import_template_{entity}.csv` / `.xlsx`. Schema: `schemas/{entity}.v*.json`.")
        return
    data = up.getvalue()
    sheet = None
    if up.name.lower().endswith(".xlsx"):
        sheets = importer.list_sheets(data)
        sheet = st.selectbox("Sheet", sheets, key=f"{key}_sheet")
    try:
        df = importer.read_table(data, up.name, sheet)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read file: {exc}")
        return
    st.caption(f"{len(df)} rows, {len(df.columns)} columns. SHA-256 `{importer.sha256_bytes(data)[:16]}…`")
    provider = provider_default
    preset = {}
    if allow_mapping_file:
        provider = st.text_input("Provider label (e.g. csv_import, vendor:atlas_lab_brandwatch)", provider_default, key=f"{key}_prov")
        mfile = st.file_uploader("Optional saved mapping (.json)", type=["json"], key=f"{key}_map")
        if mfile:
            m = json.loads(mfile.getvalue())
            preset = m.get("mapping", {})
            provider = m.get("provider", provider)
            st.caption(f"Loaded mapping for provider `{provider}`")
    suggested = importer.suggest_mapping(entity, list(df.columns))
    options = ["— not mapped —"] + list(df.columns)
    mapping = {}
    with st.expander("Column mapping", expanded=True):
        cols = st.columns(3)
        for i, spec in enumerate(SCHEMAS[entity]):
            default = preset.get(spec.name) or suggested.get(spec.name)
            idx = options.index(default) if default in options else 0
            sel = cols[i % 3].selectbox(f"{spec.name}{' *' if spec.required else ''}", options, index=idx,
                                        key=f"{key}_m_{spec.name}", help=spec.description)
            mapping[spec.name] = None if sel == options[0] else sel
        st.download_button("Save this mapping (.json)", json.dumps({"provider": provider, "mapping": mapping}, indent=2),
                           file_name=f"mapping_{provider.replace(':', '_')}.json", key=f"{key}_dlmap")
    tz = None
    if entity == "posts":
        tz = st.text_input("Source timezone for timestamps WITHOUT an offset (leave blank to reject them)", "", key=f"{key}_tz") or None
    pv = importer.preview(conn, entity, data, up.name, mapping, provider=provider, sheet_name=sheet, source_timezone=tz)
    if pv.file_errors:
        for e in pv.file_errors:
            st.error(e)
        return
    st.markdown("**Preview (nothing written yet)**")
    st.write(pv.counts())
    if pv.already_imported:
        st.warning("This exact file (same checksum) has already been imported.")
    st.dataframe(pv.to_frame(), use_container_width=True, hide_index=True)
    with st.form(f"{key}_commit"):
        note = st.text_area("Authorization note (required): who authorized storing this file locally, and under which approval?")
        reimp = st.checkbox("Allow re-import of an identical file (records a new observation batch)")
        caps = st.checkbox("Store captions", value=True, disabled=(entity != "posts"),
                           help="Untick if the protocol does not permit storing caption text.")
        if st.form_submit_button("Commit valid rows"):
            try:
                res = importer.commit(conn, pv, note, allow_reimport=reimp, store_captions=caps)
                st.success(f"Committed: {res}")
            except importer.ImportBlocked as exc:
                st.error(str(exc))
