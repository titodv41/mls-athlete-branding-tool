"""MLS Athlete Branding Research Tool — local Streamlit app.

Launch:  streamlit run app.py
"""
from dotenv import load_dotenv
import streamlit as st

load_dotenv()
st.set_page_config(page_title="MLS Athlete Branding — Research Tool", layout="wide")

from app_pages.common import sidebar  # noqa: E402

pages = [
    st.Page("app_pages/roster.py", title="Roster", default=True),
    st.Page("app_pages/collect.py", title="Collect"),
    st.Page("app_pages/posts.py", title="Posts"),
    st.Page("app_pages/review.py", title="Review"),
    st.Page("app_pages/export_page.py", title="Export"),
]
nav = st.navigation(pages)
sidebar()
nav.run()
