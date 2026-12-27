"""Streamlit entry point for Zippto Night Owl Intelligence."""

import duckdb
import streamlit as st

from app.components.brand import page_icon, render_header_brand
from app.components.theme import inject_theme
from src.config import DUCKDB_PATH


st.set_page_config(
    page_title="Night Owl | Zippto",
    page_icon=page_icon(),
    layout="wide",
    initial_sidebar_state="collapsed",
)
inject_theme()
overview = st.Page("overview.py", title="Executive Overview", icon=":material/space_dashboard:", default=True)
simulator = st.Page("simulator.py", title="Break-even Simulator", icon=":material/calculate:")
lab = st.Page("experiment_lab.py", title="Experiment Lab", icon=":material/science:")
evidence = st.Page("evidence_centre.py", title="Evidence Centre", icon=":material/folder_open:")
page = st.navigation((overview, lab, evidence, simulator), position="hidden")
with st.container(key="app_shell"):
    brand, destinations = st.columns([1, 1])
    with brand:
        render_header_brand()
    with destinations:
        with st.container(key="header_links", horizontal=True, horizontal_alignment="right", gap="small"):
            st.page_link(overview, label="Overview")
            st.page_link(lab, label="Experiment Lab")
            st.page_link(evidence, label="Evidence Centre")
            st.page_link(simulator, label="Simulator")
with st.sidebar:
    st.page_link(overview, width="stretch")
    st.page_link(lab, width="stretch")
    st.page_link(evidence, width="stretch")
    st.page_link(simulator, width="stretch")

if page.url_path not in (lab.url_path, evidence.url_path) and not DUCKDB_PATH.is_file():
    st.error("The Night Owl DuckDB database is missing from data/processed/.")
    st.info("Run `python -m src.db` from the project root with the original inputs in data/raw/.")
    st.stop()

try:
    page.run()
except (duckdb.Error, FileNotFoundError) as exc:
    st.error("The dashboard could not read the prepared Night Owl database.")
    with st.expander("Database error"):
        st.code(str(exc))
