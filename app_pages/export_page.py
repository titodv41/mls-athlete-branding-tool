import streamlit as st

from app_pages.common import banner, get_conn
from mlsbrand import export

conn = get_conn()
st.title("Export")
banner(conn)
st.markdown("Timestamped XLSX (tabs: Summary, Players, Posts, Coding, Codebook, Coverage, Run Metadata, Data Dictionary, "
            "Source Restrictions) or a ZIP of UTF-8 CSVs. IDs are written as text; dates as ISO-8601 UTC. "
            "**Export only data you are authorized to share.**")
caps = st.checkbox("Include caption text", value=False, help="Leave off unless the protocol permits sharing caption text.")
tables = export.build_tables(conn, caps)
st.subheader("Summary counts and missingness")
st.dataframe(tables["Summary"], hide_index=True)
c1, c2 = st.columns(2)
if c1.button("Build Excel export", type="primary"):
    p = export.export_xlsx(conn, "exports", caps)
    st.session_state["xlsx"] = p
if c2.button("Build CSV (zip) export"):
    st.session_state["zip"] = export.export_csv_zip(conn, "exports", caps)
for k, mime in (("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), ("zip", "application/zip")):
    if k in st.session_state:
        p = st.session_state[k]
        st.download_button(f"Download {p.name}", p.read_bytes(), file_name=p.name, mime=mime, key=f"dl_{k}")
with st.expander("Data dictionary"):
    st.dataframe(tables["Data Dictionary"], hide_index=True, use_container_width=True)
with st.expander("Source restrictions"):
    st.dataframe(tables["Source Restrictions"], hide_index=True, use_container_width=True)
