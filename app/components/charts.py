"""Shared presentation for analytical Plotly charts."""

import plotly.graph_objects as go
import streamlit as st

from app.components.theme import FONT_BODY, PALETTE


def render_chart(figure: go.Figure, *, key: str, height: int = 255) -> None:
    margins = {"l": 12, "r": 16, "t": 22, "b": 20} | figure.layout.margin.to_plotly_json()
    legend = {"orientation": "h", "x": 0, "y": 1.06, "xanchor": "left", "yanchor": "bottom"}
    legend.update(figure.layout.legend.to_plotly_json())
    figure.update_layout(
        height=height,
        margin=margins,
        paper_bgcolor=PALETTE["surface"],
        plot_bgcolor=PALETTE["surface"],
        font=dict(family=FONT_BODY, color=PALETTE["text"], size=12),
        hoverlabel=dict(bgcolor=PALETTE["surface"], font_color=PALETTE["text"]),
        legend=legend,
        hovermode="closest",
        uirevision=key,
        dragmode=False,
    )
    figure.update_xaxes(fixedrange=True, showgrid=False, automargin=True)
    figure.update_yaxes(
        fixedrange=True, gridcolor=PALETTE["border"], zerolinecolor=PALETTE["muted"], automargin=True
    )
    st.plotly_chart(
        figure,
        key=key,
        width="stretch",
        theme=None,
        config={"displayModeBar": False, "scrollZoom": False, "doubleClick": False},
    )
