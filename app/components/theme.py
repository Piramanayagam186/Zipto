"""Night Owl visual tokens and presentation helpers."""

from html import escape
from math import isfinite

import streamlit as st

PALETTE = {
    "background": "#FAF9FC",
    "surface": "#FFFFFF",
    "lavender": "#F0EBF8",
    "primary": "#7656B5",
    "plum": "#392653",
    "accent": "#B8A4DD",
    "active": "#DFD3F1",
    "text": "#282333",
    "muted": "#686174",
    "border": "#E5DFEE",
    "positive": "#18794E",
    "negative": "#B42318",
    "paper": "#FFFDFA",
}

FONT_BODY = "Segoe UI, system-ui, sans-serif"


def inject_theme() -> None:
    tokens = ";".join(f"--no-{name}:{value}" for name, value in PALETTE.items())
    st.html(
        f"<style>:root{{{tokens}}}</style>"
        """
        <style>
        :root {
            --no-body: "Segoe UI", system-ui, sans-serif;
            --no-mono: "Cascadia Mono", Consolas, monospace;
        }
        .stApp { font-family: var(--no-body); }
        [data-testid="stMainBlockContainer"] {
            max-width: 1512px;
            padding: 60px 28px 48px;
        }
        header[data-testid="stHeader"] {
            height: 0;
            background: transparent;
            border: 0;
        }
        [data-testid="stExpandSidebarButton"],
        [data-testid="stSidebarCollapseButton"] { visibility: hidden !important; }
        [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"] { display: none; }
        .st-key-app_shell {
            position: fixed;
            z-index: 1100;
            inset: 0 0 auto;
            width: 100% !important;
            min-height: 50px;
            padding: 4px 16px 4px 8px;
            background: var(--no-surface);
            border-bottom: 1px solid var(--no-border);
        }
        .st-key-app_shell [data-testid="stHorizontalBlock"]:has(.no-app-brand) {
            display: grid;
            grid-template-columns: auto minmax(0, 1fr);
            align-items: center;
            gap: 8px;
        }
        .st-key-app_shell [data-testid="stHorizontalBlock"]:has(.no-app-brand) > [data-testid="stColumn"] {
            width: auto;
            min-width: 0;
        }
        .no-app-brand { display: flex; align-items: center; gap: 7px; color: var(--no-plum); font-size: 18px; font-weight: 750; white-space: nowrap; }
        .no-app-brand .no-logo { width: 27px; height: 27px; }
        #night-owl-menu {
            display: grid; place-items: center; width: 38px; height: 38px; flex: none;
            background: transparent; color: var(--no-plum); border: 0; border-radius: 6px;
            font: 20px/1 var(--no-body); cursor: pointer;
        }
        #night-owl-menu:hover, #night-owl-menu[aria-expanded="true"] { background: var(--no-lavender); }
        :is(.st-key-header_links, [data-testid="stSidebar"]) [data-testid="stPageLink"] a[aria-current="page"] {
            background: var(--no-active); font-weight: 650;
        }
        [data-testid="stSidebar"]:has(button[aria-label="Collapse sidebar"]) {
            width: 232px !important;
            min-width: 232px !important;
            max-width: 232px !important;
        }
        [data-testid="stSidebar"] {
            border-inline-end: 1px solid var(--no-border);
            top: 50px !important;
            height: calc(100dvh - 50px) !important;
        }
        [data-testid="stSidebarHeader"] {
            height: 0;
            margin-bottom: 0;
        }
        [data-testid="stSidebarUserContent"] {
            padding: 12px 0 24px;
        }
        [data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] { gap: 4px; }
        [data-testid="stSidebar"] [data-testid="stPageLink"] a {
            min-height: 38px;
            padding: 7px 8px;
            border-radius: 6px;
            color: var(--no-plum);
        }
        [data-testid="stSidebar"] [data-testid="stPageLink"] a[aria-current="page"] {
            background: var(--no-active);
            font-weight: 650;
        }
        [data-testid="stSidebar"] [data-testid="stPageLink"] a:hover { background: var(--no-active); }
        :is(button, a, input, summary):focus-visible {
            outline: 2px solid var(--no-primary);
            outline-offset: 2px;
        }
        .no-brand { display: flex; align-items: center; gap: 8px; padding: 4px 8px 20px; }
        .no-logo { width: 32px; height: 32px; object-fit: contain; flex: none; }
        .no-brand-name { font-size: 21px; line-height: 1.05; font-weight: 750; color: var(--no-plum); }
        .no-brand-parent { color: var(--no-muted); font-size: 11px; margin-top: 4px; }
        .no-page-head .no-page-title {
            font: 720 clamp(25px, 2.3vw, 34px)/1.12 var(--no-body);
            letter-spacing: -.045em;
            color: var(--no-plum);
            margin: 0;
            padding: 0;
        }
        .no-page-head .no-page-sub { margin: 4px 0 0; font-size: 14px; color: var(--no-muted); }
        .no-scope-line { font-size: 13px; color: var(--no-muted); overflow-wrap: anywhere; }
        .no-scope-line strong { color: var(--no-plum); margin-inline-end: 8px; }
        .st-key-overview_page_heading .no-scope-line { text-align: right; }
        .st-key-overview_filters {
            background: var(--no-surface);
            border: 1px solid var(--no-border);
            border-radius: 8px;
            padding: 10px 12px 8px;
        }
        .st-key-overview_filters { gap: 8px; }
        .st-key-overview_filters [data-testid="stHorizontalBlock"] { align-items: end; gap: 8px; }
        :is(.st-key-overview_filters, .st-key-scenario_workbench) [data-testid="stWidgetLabel"] { min-height: 0; }
        :is(.st-key-overview_filters, .st-key-scenario_workbench) [data-testid="stWidgetLabel"] p { font-size: 13px; }
        .st-key-overview_filters [data-testid="stExpander"] details { border: 0; }
        .st-key-overview_filters [data-testid="stExpander"] summary { padding: 4px 0; min-height: 28px; }
        .st-key-overview_filters .stButton button { white-space: nowrap; }
        .no-verdict {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px 24px;
            padding: 12px 16px;
            background: var(--no-lavender);
            border: 1px solid var(--no-border);
            border-inline-start: 3px solid var(--no-primary);
            border-radius: 7px;
        }
        .no-verdict-label { color: var(--no-plum); font-size: 13px; font-weight: 650; }
        .no-verdict-figure {
            color: var(--no-plum);
            font: 740 clamp(24px, 2.7vw, 34px)/1.15 var(--no-body);
            letter-spacing: -.035em;
            font-variant-numeric: tabular-nums;
        }
        .no-verdict-copy { flex: 1 1 245px; }
        .no-verdict-headline { font-size: 14px; color: var(--no-plum); font-weight: 650; }
        .no-verdict .no-verdict-desc { font-size: 13px; color: var(--no-muted); margin: 3px 0 0; }
        .no-kpi-strip {
            display: grid;
            grid-template-columns: repeat(6, minmax(0, 1fr));
            padding: 10px 0;
            border-block: 1px solid var(--no-border);
            background: var(--no-surface);
            margin: 0;
        }
        .stHtml dl.no-kpi-strip { padding-inline: 0; }
        .no-kpi-cell { padding: 3px 12px; border-inline-end: 1px solid var(--no-border); min-width: 0; }
        .no-kpi-cell:last-child { border-inline-end: 0; }
        .no-kpi-label { color: var(--no-muted); font-size: 12px; font-weight: 600; }
        .no-kpi-label abbr[title] { text-underline-offset: 3px; cursor: help; }
        .no-kpi-value {
            color: var(--no-text);
            font-size: clamp(16px, 1.55vw, 23px);
            font-weight: 700;
            font-variant-numeric: tabular-nums;
            letter-spacing: -.024em;
            margin: 2px 0 0;
        }
        .no-kpi-sub { display: block; color: var(--no-muted); font-size: 11px; font-weight: 400; letter-spacing: 0; }
        .no-section-head {
            display: flex;
            justify-content: space-between;
            flex-wrap: wrap;
            align-items: baseline;
            gap: 4px 16px;
            min-width: 0;
            padding: 0 0 7px;
            border-bottom: 1px solid var(--no-border);
        }
        .no-section-head .no-section-title { font: 700 17px/1.2 var(--no-body); color: var(--no-plum); margin: 0; padding: 0; }
        .no-section-meta { color: var(--no-muted); font-size: 12px; }
        .st-key-overview_lead [data-testid="stVerticalBlock"],
        .st-key-scenario_workbench [data-testid="stVerticalBlock"] { gap: 12px; }
        .st-key-city_comparison {
            background: var(--no-surface);
            border: 1px solid var(--no-border);
            border-radius: 8px;
            padding: 14px;
        }
        .st-key-city_rows [data-testid="stHorizontalBlock"] { align-items: center; gap: 12px; }
        .st-key-city_rows [data-testid="stVerticalBlock"] { gap: 5px; }
        .st-key-city_rows [data-testid="stButton"] button { justify-content: flex-start; min-height: 30px; border-color: transparent; }
        .st-key-city_rows [data-testid="stButton"] button:hover { background: var(--no-lavender); }
        .no-city-track { position: relative; height: 18px; background: var(--no-background); }
        .no-city-track::before { content: ""; position: absolute; inset: 0 auto 0 50%; border-inline-start: 1px solid var(--no-muted); }
        .no-city-bar { position: absolute; top: 4px; height: 10px; background: var(--no-primary); border-radius: 2px; }
        .no-city-bar.loss { background: var(--no-accent); }
        .no-city-value { text-align: right; color: var(--no-plum); font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap; }
        .no-city-name { color: var(--no-plum); font-size: 13px; font-weight: 650; overflow-wrap: anywhere; }
        .no-city-axis { color: var(--no-muted); text-align: center; font-size: 11px; }
        .no-receipt {
            background: var(--no-paper);
            border: 1px solid var(--no-border);
            border-top: 3px solid var(--no-accent);
            border-radius: 4px;
            padding: 12px 14px;
            color: var(--no-text);
        }
        .no-receipt-header {
            display: flex;
            align-items: center;
            gap: 8px;
            padding-bottom: 10px;
            border-bottom: 1px dashed var(--no-accent);
            margin-bottom: 6px;
        }
        .no-receipt-header .no-logo { width: 23px; height: 23px; }
        .no-receipt-store { font-size: 14px; font-weight: 700; color: var(--no-plum); }
        .no-receipt-meta { font-size: 11px; color: var(--no-muted); margin-top: 2px; }
        .stHtml dl.no-receipt-lines { margin: 0; padding: 0; }
        .no-receipt-row {
            display: grid;
            grid-template-columns: minmax(0, 1fr) auto;
            align-items: baseline;
            gap: 8px;
            padding: 3px 0;
            font-size: 12px;
        }
        .no-receipt-row .lbl { min-width: 0; overflow-wrap: anywhere; }
        .no-receipt-row .val { margin: 0; text-align: right; font-family: var(--no-mono); font-variant-numeric: tabular-nums; }
        .no-receipt-sub { border-top: 1px dashed var(--no-accent); margin-top: 5px; padding-top: 5px; font-weight: 650; }
        .no-receipt-total { border-top: 1px solid var(--no-plum); margin-top: 6px; padding-top: 7px; font-weight: 750; }
        .no-receipt-total .neg { color: var(--no-negative); }
        .no-receipt-total .pos { color: var(--no-positive); }
        .no-receipt-foot { border-top: 1px dashed var(--no-accent); margin-top: 7px; padding-top: 7px; color: var(--no-muted); font-size: 11px; }
        .stHtml .no-table {
            width: 100%; border-collapse: collapse; border: 0; margin: 0;
            background: var(--no-surface); color: var(--no-text); font-size: 13px;
            font-variant-numeric: tabular-nums;
        }
        .stHtml .no-table :is(th,td) { padding: 8px 9px; border: 0; border-bottom: 1px solid var(--no-border); text-align: left; vertical-align: top; }
        .stHtml .no-table thead th { background: var(--no-lavender); color: var(--no-plum); font-size: 12px; font-weight: 650; }
        .stHtml .no-table tbody th { font-weight: 650; color: var(--no-plum); }
        .stHtml .no-table tbody tr:nth-child(even) { background: var(--no-background); }
        .stHtml .no-table .no-number { text-align: right; }
        .stHtml .no-table .no-loss { color: var(--no-negative); }
        .stHtml .no-table .no-gain { color: var(--no-positive); }
        .no-insight-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
        .no-insight-item { border-inline-start: 2px solid var(--no-accent); padding-inline-start: 12px; }
        .no-insight-title { font-size: 14px; color: var(--no-plum); font-weight: 650; }
        .no-insight-item .no-insight-body { font-size: 13px; color: var(--no-muted); margin: 4px 0 0; }
        @media (max-width: 1100px) {
            .no-kpi-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 0; }
            .no-kpi-cell:nth-child(3n) { border-inline-end: 0; }
        }
        @media (max-width: 900px) {
            [data-testid="stMainBlockContainer"] { padding: 58px 20px 32px; }
            :is(
                .st-key-overview_lead [data-testid="stHorizontalBlock"]:has(.st-key-city_comparison),
                .st-key-overview_trends [data-testid="stHorizontalBlock"],
                .st-key-scenario_workbench [data-testid="stHorizontalBlock"]:has(.st-key-reset_scenario)
            ) { flex-wrap: wrap; }
            :is(
                .st-key-overview_lead [data-testid="stHorizontalBlock"]:has(.st-key-city_comparison),
                .st-key-overview_trends [data-testid="stHorizontalBlock"],
                .st-key-scenario_workbench [data-testid="stHorizontalBlock"]:has(.st-key-reset_scenario)
            ) > [data-testid="stColumn"] {
                width: 100%; flex: 0 0 100%;
            }
        }
        @media (max-width: 1150px) {
            .st-key-app_shell [data-testid="stHorizontalBlock"]:has(.no-app-brand) {
                grid-template-columns: 1fr;
                gap: 0;
            }
            .st-key-header_links [data-testid="stHorizontalBlock"] { justify-content: space-evenly; }
            [data-testid="stMainBlockContainer"] { padding-top: 96px; }
        }
        @media (max-width: 660px) {
            .st-key-evidence_issues thead { position: absolute; clip-path: inset(50%); }
            .st-key-evidence_issues tbody tr { display: grid; grid-template-columns: 1fr auto; }
            .st-key-evidence_issues tbody td:nth-child(n+3) { grid-column: 1/-1; }
            .st-key-evidence_issues tbody td:last-child { color: var(--no-positive); }
        }
        @media (max-width: 980px) {
            .st-key-header_links [data-testid="stIconMaterial"] { display: none; }
        }
        @media (max-width: 815px) {
            .st-key-header_links [data-testid="stHorizontalBlock"] {
                display: grid; grid-template-columns: 1fr 1fr; gap: 0;
            }
            [data-testid="stMainBlockContainer"] { padding-top: 164px; }
        }
        @media (max-width: 550px) {
            [data-testid="stMainBlockContainer"] { padding-inline: 12px; }
            .st-key-overview_page_heading .no-scope-line { text-align: left; }
            .st-key-app_shell { padding-inline: 4px 8px; }
            .no-app-brand { gap: 4px; font-size: 16px; }
            .no-app-brand .no-logo { width: 21px; height: 21px; }
            .st-key-header_links [data-testid="stIconMaterial"] { display: none; }
            .st-key-header_links [data-testid="stPageLink"] a { padding-inline: 7px; white-space: nowrap; font-size: 13px; }
            .stHtml .no-table-wide thead { position: absolute; clip-path: inset(50%); width: 1px; height: 1px; overflow: hidden; }
            .stHtml .no-table-wide :is(tbody, tr, th, td) { display: block; width: 100%; }
            .stHtml .no-table-wide tbody tr { border-bottom: 1px solid var(--no-border); padding: 6px 0; }
            .stHtml .no-table-wide tbody :is(th,td) { border: 0; padding-block: 4px; }
            .stHtml .no-table-wide tbody td { display: flex; justify-content: space-between; gap: 8px; }
            .stHtml .no-table-wide tbody td::before { content: attr(data-label); color: var(--no-muted); text-align: left; }
            .st-key-overview_filters [data-testid="stHorizontalBlock"]:has(.st-key-overview_city) {
                display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
            }
            .st-key-overview_filters [data-testid="stHorizontalBlock"]:has(.st-key-overview_city) > [data-testid="stColumn"] {
                width: auto; min-width: 0;
            }
            .st-key-overview_filters [data-testid="stHorizontalBlock"]:has(.st-key-overview_city) > [data-testid="stColumn"]:has(.st-key-overview_dates) {
                grid-column: 1 / -1;
            }
            .st-key-city_rows [data-testid="stHorizontalBlock"] {
                display: grid; grid-template-columns: minmax(82px, 1fr) minmax(48px, 1.2fr) auto; gap: 6px;
            }
            .st-key-city_rows [data-testid="stColumn"] { width: auto; min-width: 0; }
            .no-insight-list { grid-template-columns: 1fr; }
        }
        </style>
        """
    )


def render_page_header(title: str, subtitle: str = "") -> None:
    sub = f'<p class="no-page-sub">{escape(subtitle)}</p>' if subtitle else ""
    st.html(f'<div class="no-page-head"><h1 class="no-page-title">{escape(title)}</h1>{sub}</div>')


def render_section_header(title: str, meta: str = "") -> None:
    meta_html = f'<span class="no-section-meta">{escape(meta)}</span>' if meta else ""
    st.html(f'<div class="no-section-head"><h2 class="no-section-title">{escape(title)}</h2>{meta_html}</div>')


def fmt_inr(value: float | None, decimals: int = 2, signed: bool = False) -> str:
    if value is None or not isfinite(value):
        return "—"
    rounded = round(value, decimals)
    sign = "−" if rounded < 0 else "+" if rounded > 0 and signed else ""
    return f"{sign}₹{abs(rounded):,.{decimals}f}"


def fmt_inr_compact(value: float | None) -> str:
    if value is None or not isfinite(value):
        return "—"
    for scale, unit, precision in ((1e7, " Cr", 2), (1e5, " L", 2), (1e3, "K", 1)):
        if abs(value) >= scale:
            return fmt_inr(value / scale, precision) + unit
    return fmt_inr(value, 0)
