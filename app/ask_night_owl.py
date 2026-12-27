"""Session-local conversations using the same report router as React."""
import streamlit as st
from pydantic import ValidationError

from app.components.theme import render_page_header
from src.ask import AskRequest, SnapshotUnavailable, route, safe_read, suggestions
from src.evidence import download_path

PAGES = {"evidence": "evidence_centre.py", "demand": "demand_insights.py",
         "overview": "overview.py", "experiment": "experiment_lab.py", "simulator": "simulator.py"}

render_page_header("Ask Night Owl", "Rule-based analytics assistant · Verified reports")
history = st.session_state.setdefault("owl_turns", [])
try:
    options = safe_read(suggestions)
except SnapshotUnavailable as exc:
    st.error(str(exc))
    st.stop()

tools, clear = st.columns([3, 1])
with clear:
    if st.button("Clear chat", disabled=not history, width="stretch"):
        history.clear()
        st.rerun()
with tools:
    st.caption("Last 20 turns in this session. Avoid personal information.")

question = None
with st.expander("Suggested questions"):
    for i, prompt in enumerate(options.prompts):
        if st.button(prompt, key=f"suggest_{i}", width="stretch"):
            question = prompt
with st.expander("Official questions and night stores"):
    choice = st.selectbox("Official question", [f"Q{i} · {q}" for i, q in enumerate(options.questions, 1)])
    if st.button("Ask official question"):
        question = choice.split(" · ")[0]
    store = st.selectbox("Night store", options.stores)
    if st.button("Check store margin"):
        question = f"Night margin for {store}"

typed = st.chat_input("Ask a business question or enter Q1 to Q12", max_chars=400)
if typed or question:
    try:
        req = AskRequest(question=typed or question, previous_topic=history[-1][1].topic if history else None)
        result = safe_read(route, req)
        history.append((req.question, result))
        del history[:-20]
        st.rerun()
    except ValidationError:
        st.warning("Enter a single line of up to 400 characters.")
    except SnapshotUnavailable as exc:
        st.error(str(exc))

if not history:
    st.info("Ask about profitability, the free delivery experiment, demand or a cost change. "
            "Try “What happens if rider costs decrease by ₹10?”")

for i, (prompt, result) in enumerate(history):
    with st.chat_message("user", avatar=":material/person:"):
        st.text(prompt)
    with st.chat_message("assistant", avatar=":material/forum:"):
        st.markdown(f"**{result.title}**")
        st.markdown(result.answer.replace("\n", "  \n"))
        if result.detail:
            st.caption(result.detail.replace("\n", "  \n"))
        if result.page == "memo":
            st.download_button("CFO memo (PDF)", download_path("memo").read_bytes(), file_name="CFO-Memo.pdf",
                               mime="application/pdf", key=f"ask_memo_{i}")
        elif result.page:
            label, _, citation = result.source.partition(" · ")
            st.caption(citation)
            st.page_link(PAGES[result.page], label=label, icon=":material/open_in_new:")
if history and history[-1][1].topic:
    st.caption("Try a follow-up such as “What about Mumbai?”")
