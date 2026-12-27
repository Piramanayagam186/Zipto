"""Accessible, formatted tables for the dashboard's aggregated results."""

from html import escape
from typing import Iterable, Sequence

import streamlit as st


def table(label: str, headings: Sequence[str], rows: Iterable[Sequence[str]], *, numeric: set[int]) -> None:
    header = "".join(
        f'<th scope="col" class="{("no-number" if index in numeric else "")}">{escape(heading)}</th>'
        for index, heading in enumerate(headings)
    )
    body = []
    for row in rows:
        cells = []
        for index, value in enumerate(row):
            tag = "th" if index == 0 else "td"
            scope = ' scope="row"' if index == 0 else ""
            classes = ["no-number"] if index in numeric else []
            if value.startswith(("−₹", "+₹")):
                classes.append("no-loss" if value.startswith("−") else "no-gain")
            cells.append(
                f'<{tag}{scope} class="{" ".join(classes)}" data-label="{escape(headings[index])}">'
                f'{escape(value)}</{tag}>'
            )
        body.append(f'<tr>{"".join(cells)}</tr>')
    wide = " no-table-wide" if len(headings) >= 5 else ""
    st.html(
        f'<table class="no-table{wide}" aria-label="{escape(label)}"><thead><tr>{header}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table>'
    )


def count(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"
