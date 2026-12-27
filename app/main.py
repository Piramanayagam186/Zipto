"""Streamlit entry point for Zippto Night Owl Intelligence."""

import sys
from pathlib import Path

import duckdb
import streamlit as st

# The Streamlit CLI may add only app/ to the import path.
root = str(Path(__file__).resolve().parents[1])
if root not in sys.path:
    sys.path.insert(0, root)

from app.components.brand import page_icon, render_header_brand
from app.components.theme import inject_theme
from src.bootstrap import ProvisioningError, ensure_database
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
demand = st.Page("demand_insights.py", title="Demand Insights", icon=":material/insights:")
ask = st.Page("ask_night_owl.py", title="Ask Night Owl", icon=":material/forum:")
page = st.navigation((overview, lab, evidence, demand, ask, simulator), position="hidden")
with st.container(key="app_shell"):
    brand, destinations = st.columns([1, 1])
    with brand:
        render_header_brand()
    with destinations:
        with st.container(key="header_links", horizontal=True, horizontal_alignment="right", gap="small"):
            st.page_link(overview, label="Overview")
            st.page_link(lab, label="Experiment Lab")
            st.page_link(evidence, label="Evidence Centre")
            st.page_link(demand, label="Demand Insights")
            st.page_link(ask, label="Ask Night Owl")
            st.page_link(simulator, label="Simulator")
with st.sidebar:
    st.page_link(overview, width="stretch")
    st.page_link(lab, width="stretch")
    st.page_link(evidence, width="stretch")
    st.page_link(demand, width="stretch")
    st.page_link(ask, width="stretch")
    st.page_link(simulator, width="stretch")

if page.url_path not in (lab.url_path, evidence.url_path, demand.url_path, ask.url_path):
    try:
        if DUCKDB_PATH.is_file():
            ensure_database()
        else:
            with st.spinner("Verifying Night Owl inputs and preparing the database. Please keep this tab open."):
                ensure_database()
    except ProvisioningError as exc:
        st.error(str(exc))
        st.info("Experiment Lab, Evidence Centre, Demand Insights and Ask Night Owl remain available above.")
        if st.button("Retry initialization"):
            st.rerun()
        st.stop()

try:
    page.run()
except (duckdb.Error, FileNotFoundError):
    st.error("The dashboard could not read the prepared Night Owl database.")
