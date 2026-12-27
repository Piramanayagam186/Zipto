"""Display components for contribution figures and the grocery receipt."""

from html import escape

import streamlit as st

from app.components.brand import logo_markup
from app.components.theme import fmt_inr


def render_contribution(label: str, value: float | None, headline: str, detail: str) -> None:
    st.html(
        f'<section class="no-verdict" aria-label="{escape(label)}">'
        f'<div><div class="no-verdict-label">{escape(label)}</div>'
        f'<div class="no-verdict-figure">{fmt_inr(value)}</div></div>'
        f'<div class="no-verdict-copy"><div class="no-verdict-headline">{escape(headline)}</div>'
        f'<p class="no-verdict-desc">{escape(detail)}</p></div></section>'
    )


def render_receipt(
    title: str,
    meta: str,
    lines: list[tuple[str, float | None, str]],
    note: str,
) -> None:
    rows = []
    for label, amount, emphasis in lines:
        tone = ""
        if emphasis == "total" and amount is not None:
            tone = "neg" if amount < 0 else "pos"
        css = f" no-receipt-{emphasis}" if emphasis else ""
        rows.append(
            f'<div class="no-receipt-row{css}"><dt class="lbl">{escape(label)}</dt>'
            f'<dd class="val {tone}">{fmt_inr(amount)}</dd></div>'
        )
    st.html(
        f'<section class="no-receipt" aria-label="{escape(title)}">'
        f'<div class="no-receipt-header">{logo_markup()}<div><div class="no-receipt-store">{escape(title)}</div>'
        f'<div class="no-receipt-meta">{escape(meta)}</div></div></div>'
        f'<dl class="no-receipt-lines">{"".join(rows)}</dl>'
        f'<div class="no-receipt-foot">{escape(note)}</div></section>'
    )
