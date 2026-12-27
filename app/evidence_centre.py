"""Submission evidence works independently of the local API."""
import streamlit as st

from app.components.tables import table
from app.components.theme import render_page_header, render_section_header
from src.evidence import DOWNLOADS, download_path, read_evidence


def grid(title, data):
    table(title, data.headers, data.rows, numeric=set(range(1, len(data.headers))))


render_page_header("Evidence Centre", "Night Owl · Submission files and supporting calculations")
with st.container(horizontal=True):
    for key, (label, filename, mime) in DOWNLOADS.items():
        path = download_path(key)
        if path.is_file():
            st.download_button(label, path.read_bytes(), filename, mime, on_click="ignore")
        else:
            st.caption(f"{label} unavailable")
try:
    data = read_evidence()
except (OSError, ValueError):
    st.error("Evidence unavailable. Regenerate the submission files.")
    st.stop()

audit, questions = st.tabs(["Data Quality", "Business Questions"])
with audit:
    render_section_header("Row reconciliation", "Full raw file")
    grid("Row reconciliation", data.quality.reconciliation)
    st.caption("Only the changes above reduce the delivery count. Corrections overlap. "
               "Cancelled orders remain in the audit table.")
    render_section_header("Cleaning and validation")
    with st.container(key="evidence_issues"):
        table("Quality checks", data.quality.issues.headers, data.quality.issues.rows, numeric=set())
    with st.expander("Original SHA-256 checksums at export"):
        st.json(data.quality.checksums)
with questions:
    st.caption("All 16 weeks span 3 Aug – 22 Nov 2026. Launch was 28 Sep. Night covers 00:00–03:59 IST. "
               "Use DuckDB from the project root with data/processed/night_owl.duckdb. Q11 reads the raw CSV.")
    for q in data.questions:
        with st.expander(f"Q{q.number} · {q.question}"):
            st.caption(q.scope)
            st.write(q.answer)
            grid(f"Q{q.number} result", q.result)
            st.write(q.definition)
            st.caption(q.source)
            st.code(q.sql, language="sql")
    render_section_header("Post-launch contribution per order", "INR")
    st.write(data.economics_note)
    grid("City night shifts", data.shifts)
    with st.expander("Hourly variable contribution · IST"):
        grid("Hourly variable CM", data.hourly)
