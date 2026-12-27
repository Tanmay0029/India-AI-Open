"""
Zippto Night Owl — Public Interactive Dashboard (M5 + Bonus 3 Ask-the-Data)

Deployment-ready for Streamlit Community Cloud:
- Reads compact Parquet files from data/processed/ (no write-lock, <1s boot).
- Every KPI recomputes live across City, Hour Band, Week, Experiment Group,
  and What-If cost assumption sliders (gm %, packaging ₹, night store ₹/night).
- Fixed night-store cost uses store_nights.parquet so zero-order store-nights
  are ALWAYS included when night orders are in view.
- Tab 5 includes a deterministic, read-only SQL "Ask the Data" chat powered by
  in-memory DuckDB (zero API key required, shows exact SQL executed).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
OUT = ROOT / "outputs"

NAVY = "#1B2A4A"
TEAL = "#0F9D8A"
CORAL = "#D94F4F"
AMBER = "#E69F00"
BLUE = "#2E6FBB"
SLATE = "#64748B"

THEMES = {
    "light": {
        "is_dark": False,
        "app_bg": "#FFFFFF",
        "sidebar_bg": "#F4F6FA",
        "header_bg": "rgba(255,255,255,0.92)",
        "surface": "#F8FAFC",
        "surface_alt": "#FFFFFF",
        "surface_hover": "#F1F5F9",
        "border": "#E2E8F0",
        "text": "#0F172A",
        "text_sec": "#475569",
        "hero_bg": "linear-gradient(120deg, #1B2A4A 0%, #243B67 100%)",
        "hero_sub": "#DCE6F5",
        "kpi_top": "#1B2A4A",
        "teal": "#0F9D8A",
        "coral": "#D94F4F",
        "amber": "#E69F00",
        "blue": "#2E6FBB",
        "line_control": "#1B2A4A",
        "grid": "#E2E8F0",
        "hover_bg": "#FFFFFF",
        "code_bg": "#F1F5F9",
        "code_text": "#0F172A",
        "th_bg": "#1B2A4A",
        "th_text": "#FFFFFF",
        "pi_fill_95": "rgba(15,157,138,0.14)",
        "pi_fill_80": "rgba(15,157,138,0.22)",
        "warn_bg": "#FFFBEB",
        "warn_border": "#F59E0B",
        "info_bg": "#EFF6FF",
        "info_border": "#3B82F6",
        "delta_bg": "rgba(15,157,138,0.12)",
        "delta_text": "#0F766E",
        "delta_neg_bg": "rgba(217,79,79,0.12)",
        "delta_neg_text": "#B91C1C",
    },
    "dark": {
        "is_dark": True,
        "app_bg": "#0B1120",
        "sidebar_bg": "#111827",
        "header_bg": "rgba(11,17,32,0.92)",
        "surface": "#151E31",
        "surface_alt": "#1B263B",
        "surface_hover": "#223049",
        "border": "#273449",
        "text": "#F1F5F9",
        "text_sec": "#94A3B8",
        "hero_bg": "linear-gradient(120deg, #0F172A 0%, #1E3A5F 100%)",
        "hero_sub": "#CBD5E1",
        "kpi_top": "#2DD4BF",
        "teal": "#2DD4BF",
        "coral": "#F87171",
        "amber": "#FBBF24",
        "blue": "#60A5FA",
        "line_control": "#93C5FD",
        "grid": "#243247",
        "hover_bg": "#1E293B",
        "code_bg": "#0F172A",
        "code_text": "#E2E8F0",
        "th_bg": "#0F172A",
        "th_text": "#E2E8F0",
        "pi_fill_95": "rgba(45,212,191,0.16)",
        "pi_fill_80": "rgba(45,212,191,0.26)",
        "warn_bg": "rgba(251,191,36,0.14)",
        "warn_border": "#FBBF24",
        "info_bg": "rgba(96,165,250,0.14)",
        "info_border": "#60A5FA",
        "delta_bg": "rgba(45,212,191,0.16)",
        "delta_text": "#5EEAD4",
        "delta_neg_bg": "rgba(248,113,113,0.18)",
        "delta_neg_text": "#FCA5A5",
    },
}

st.set_page_config(
    page_title="Zippto Night Owl | Unit Economics & Experiment Dashboard",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_theme_css(T: dict) -> None:
    st.markdown(f"""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

        html, body, .stApp,
        .stApp p, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
        .stApp label, .stApp input, .stApp textarea, .stApp button,
        .stApp td, .stApp th, .hero-bar, .themed-tbl {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }}
        /* Preserve Streamlit Material Symbols icon font (never override!) */
        [data-testid="stIconMaterial"],
        .material-symbols-rounded,
        .material-symbols-outlined,
        .material-icons {{
            font-family: 'Material Symbols Rounded', 'Material Icons' !important;
        }}
        code, pre, [data-testid="stCode"] code, [data-testid="stCodeBlock"] code {{
            font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace !important;
        }}

        .stApp {{
            background-color: {T['app_bg']} !important;
            color: {T['text']} !important;
        }}
        header[data-testid="stHeader"] {{
            background-color: {T['header_bg']} !important;
            border-bottom: 1px solid {T['border']};
        }}
        header[data-testid="stHeader"] button,
        header[data-testid="stHeader"] svg {{
            color: {T['text']} !important;
            fill: {T['text']} !important;
        }}
        section[data-testid="stSidebar"] {{
            background-color: {T['sidebar_bg']} !important;
            border-right: 1px solid {T['border']};
        }}
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] h1,
        section[data-testid="stSidebar"] h2,
        section[data-testid="stSidebar"] h3,
        section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {{
            color: {T['text']} !important;
        }}
        section[data-testid="stSidebar"] .stCaption,
        section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
        section[data-testid="stSidebar"] small {{
            color: {T['text_sec']} !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stIconMaterial"],
        section[data-testid="stSidebar"] svg {{
            color: {T['text_sec']} !important;
            fill: {T['text_sec']} !important;
        }}

        .block-container {{
            padding-top: 1.0rem;
            padding-bottom: 2rem;
        }}

        /* Typography */
        .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{
            color: {T['text']} !important;
            letter-spacing: -0.015em;
        }}
        .stApp p, .stApp li, .stApp label, .stApp [data-testid="stMarkdownContainer"] {{
            color: {T['text']} !important;
        }}
        .stApp [data-testid="stCaptionContainer"],
        .stApp [data-testid="stCaptionContainer"] p {{
            color: {T['text_sec']} !important;
        }}

        /* Hero Banner */
        .hero-bar {{
            background: {T['hero_bg']};
            padding: 1.05rem 1.35rem;
            border-radius: 12px;
            border: 1px solid {T['border']};
            color: #FFFFFF;
            margin-bottom: 0.9rem;
        }}
        .hero-bar h1 {{
            color: #FFFFFF !important;
            font-size: 1.38rem;
            font-weight: 700;
            margin: 0 0 0.25rem 0;
        }}
        .hero-bar p {{
            color: {T['hero_sub']} !important;
            font-size: 0.85rem;
            margin: 0;
        }}

        /* KPI Cards */
        div[data-testid="stMetric"] {{
            background: {T['surface']} !important;
            border: 1px solid {T['border']} !important;
            border-top: 3px solid {T['kpi_top']} !important;
            padding: 0.55rem 0.62rem !important;
            border-radius: 10px !important;
        }}
        div[data-testid="stMetricLabel"] p,
        div[data-testid="stMetricLabel"] {{
            color: {T['text_sec']} !important;
            font-size: 0.72rem !important;
            font-weight: 600 !important;
        }}
        div[data-testid="stMetricValue"],
        div[data-testid="stMetricValue"] > div {{
            color: {T['text']} !important;
            font-size: 1.18rem !important;
            font-weight: 700 !important;
            font-variant-numeric: tabular-nums;
            white-space: nowrap !important;
        }}
        div[data-testid="stMetricDelta"] {{
            background: {T['delta_bg']} !important;
            border-radius: 999px !important;
            padding: 0.12rem 0.48rem !important;
            width: fit-content !important;
            max-width: 100% !important;
        }}
        div[data-testid="stMetricDelta"] > div,
        div[data-testid="stMetricDelta"] span,
        div[data-testid="stMetricDelta"] p {{
            color: {T['delta_text']} !important;
            font-size: 0.69rem !important;
            font-weight: 600 !important;
            background: transparent !important;
        }}
        div[data-testid="stMetricDelta"] svg {{
            fill: {T['delta_text']} !important;
            color: {T['delta_text']} !important;
        }}

        /* Tabs */
        button[data-baseweb="tab"] {{
            color: {T['text_sec']} !important;
            font-weight: 500 !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            color: {T['teal']} !important;
            font-weight: 700 !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            background-color: {T['teal']} !important;
        }}
        div[data-baseweb="tab-border"] {{
            background-color: {T['border']} !important;
        }}

        /* Controls, Selectboxes, Multiselects, Popovers, Buttons, Expanders, Chat */
        div[data-baseweb="select"],
        div[data-baseweb="select"] > div,
        div[data-baseweb="select"] > div > div,
        div[data-baseweb="select"] [role="combobox"],
        div[data-testid="stMultiSelect"] > div > div,
        div[data-testid="stMultiSelect"] > div > div > div,
        div[data-testid="stSelectbox"] > div > div,
        div[data-testid="stSelectbox"] > div > div > div,
        [data-baseweb="input"],
        [data-baseweb="base-input"] {{
            background-color: {T['surface_alt']} !important;
            border-color: {T['border']} !important;
            color: {T['text']} !important;
        }}
        div[data-testid="stMultiSelect"] div[data-baseweb="select"] > div,
        div[data-testid="stSelectbox"] div[data-baseweb="select"] > div {{
            background-color: {T['surface_alt']} !important;
            border: 1px solid {T['border']} !important;
            border-radius: 8px !important;
        }}
        /* Streamlit 1.69 React-aria / BaseWeb wrapper fallback for dark inputs */
        div[data-testid="stMultiSelect"] > div > div div:not([data-baseweb="tag"]),
        div[data-testid="stSelectbox"] > div > div div {{
            background-color: transparent !important;
            color: {T['text']} !important;
        }}
        div[data-testid="stMultiSelect"] input,
        div[data-testid="stSelectbox"] input {{
            color: {T['text']} !important;
            caret-color: {T['teal']} !important;
        }}
        div[data-baseweb="select"] svg,
        div[data-testid="stSelectbox"] svg,
        div[data-testid="stMultiSelect"] svg {{
            fill: {T['text']} !important;
            color: {T['text']} !important;
        }}
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] > div,
        ul[role="listbox"],
        li[role="option"] {{
            background-color: {T['surface']} !important;
            color: {T['text']} !important;
            border-color: {T['border']} !important;
        }}
        li[role="option"]:hover,
        li[aria-selected="true"] {{
            background-color: {T['surface_hover']} !important;
        }}
        span[data-baseweb="tag"] {{
            background-color: {T['teal']} !important;
        }}
        span[data-baseweb="tag"] span {{
            color: {"#0B1120" if T["is_dark"] else "#FFFFFF"} !important;
            font-weight: 600 !important;
        }}
        span[data-baseweb="tag"] svg {{
            fill: {"#0B1120" if T["is_dark"] else "#FFFFFF"} !important;
            color: {"#0B1120" if T["is_dark"] else "#FFFFFF"} !important;
        }}
        div.stButton > button {{
            background-color: {T['surface']} !important;
            color: {T['text']} !important;
            border: 1px solid {T['border']} !important;
            border-radius: 8px !important;
            font-size: 0.78rem !important;
        }}
        div.stButton > button:hover {{
            border-color: {T['teal']} !important;
            color: {T['teal']} !important;
            background-color: {T['surface_hover']} !important;
        }}
        div[data-testid="stExpander"],
        div[data-testid="stExpander"] details {{
            background-color: {T['surface']} !important;
            border: 1px solid {T['border']} !important;
            border-radius: 8px !important;
            overflow: hidden !important;
        }}
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] details > summary,
        div[data-testid="stExpander"] details[open] > summary,
        div[data-testid="stExpander"] summary:hover,
        div[data-testid="stExpander"] summary:focus,
        div[data-testid="stExpander"] summary > span {{
            background-color: {T['surface_alt']} !important;
            color: {T['text']} !important;
            border-bottom: 1px solid {T['border']} !important;
        }}
        div[data-testid="stExpander"] details:not([open]) > summary {{
            border-bottom: none !important;
        }}
        div[data-testid="stExpander"] summary:hover {{
            background-color: {T['surface_hover']} !important;
        }}
        div[data-testid="stExpander"] summary p,
        div[data-testid="stExpander"] summary span,
        div[data-testid="stExpander"] summary div {{
            color: {T['text']} !important;
            background-color: transparent !important;
        }}
        div[data-testid="stExpander"] summary svg,
        div[data-testid="stExpander"] summary [data-testid="stIconMaterial"] {{
            color: {T['text_sec']} !important;
            fill: {T['text_sec']} !important;
        }}
        div[data-testid="stExpanderDetails"] {{
            background-color: {T['surface']} !important;
        }}
        /* Inline code pills (e.g. cost_sheet.json) outside fenced SQL blocks */
        :not(pre) > code {{
            background-color: {T['surface_alt']} !important;
            color: {T['teal']} !important;
            border: 1px solid {T['border']} !important;
            border-radius: 4px !important;
            padding: 1px 5px !important;
            font-size: 0.85em !important;
        }}
        div[data-testid="stChatMessage"] {{
            background-color: {T['surface']} !important;
            border: 1px solid {T['border']} !important;
            border-radius: 10px !important;
        }}
        div[data-testid="stChatInput"],
        div[data-testid="stChatInput"] > div,
        div[data-testid="stChatInput"] > div > div,
        div[data-testid="stChatInput"] form,
        div[data-testid="stChatInput"] textarea {{
            background-color: {T['surface_alt']} !important;
            color: {T['text']} !important;
            border-color: {T['border']} !important;
        }}
        div[data-testid="stChatInput"] textarea::placeholder {{
            color: {T['text_sec']} !important;
            opacity: 1 !important;
        }}
        div[data-testid="stChatInput"] button {{
            background-color: {T['teal']} !important;
            color: {"#0B1120" if T["is_dark"] else "#FFFFFF"} !important;
        }}
        div[data-testid="stBottom"],
        div[data-testid="stBottom"] > div {{
            background-color: {T['app_bg']} !important;
        }}
        [data-testid="stCodeBlock"] pre, pre {{
            background-color: {T['code_bg']} !important;
            color: {T['code_text']} !important;
            border: 1px solid {T['border']} !important;
        }}
        hr {{
            border-color: {T['border']} !important;
        }}
        div[data-testid="stAlert"],
        div[data-testid="stAlertContainer"],
        div[data-testid="stNotification"],
        div[role="alert"] {{
            background-color: {T['warn_bg']} !important;
            border: 1px solid {T['warn_border']} !important;
            border-radius: 8px !important;
        }}
        div[data-testid="stAlert"] p,
        div[data-testid="stAlert"] div,
        div[data-testid="stAlertContainer"] p,
        div[role="alert"] p {{
            color: {T['text']} !important;
            background: transparent !important;
        }}
        div[data-testid="stAlert"] code,
        div[role="alert"] code {{
            background-color: {T['surface']} !important;
            color: {T['amber']} !important;
            padding: 1px 4px !important;
            border-radius: 4px !important;
        }}

        /* Custom Dark-Mode Data Table */
        .themed-tbl-wrap {{
            max-height: 360px;
            overflow: auto;
            border: 1px solid {T['border']};
            border-radius: 8px;
            margin-bottom: 0.75rem;
        }}
        .themed-tbl {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.80rem;
            font-variant-numeric: tabular-nums;
            background: {T['surface']};
            color: {T['text']};
        }}
        .themed-tbl thead th {{
            position: sticky;
            top: 0;
            background: {T['th_bg']};
            color: {T['th_text']};
            text-align: left;
            padding: 0.48rem 0.65rem;
            font-weight: 600;
            border-bottom: 1px solid {T['border']};
            white-space: nowrap;
        }}
        .themed-tbl tbody td {{
            padding: 0.42rem 0.65rem;
            border-bottom: 1px solid {T['border']};
            color: {T['text']};
            white-space: nowrap;
        }}
        .themed-tbl tbody tr:nth-child(even) td {{
            background: {T['surface_alt']};
        }}
        .themed-tbl tbody tr:hover td {{
            background: {T['surface_hover']};
        }}
    </style>
    """, unsafe_allow_html=True)


def apply_plotly_theme(fig: go.Figure, T: dict) -> go.Figure:
    """Applies cohesive Light/Dark colors, fonts, gridlines & hover styles."""
    fig.update_layout(
        paper_bgcolor=T["app_bg"],
        plot_bgcolor=T["surface"] if T["is_dark"] else "#FFFFFF",
        font=dict(family="Inter, sans-serif", color=T["text"], size=12),
        title_font=dict(family="Inter, sans-serif", color=T["text"], size=14),
        legend=dict(
            font=dict(color=T["text"]),
            title=dict(font=dict(color=T["text"])),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(
            bgcolor=T["hover_bg"],
            bordercolor=T["border"],
            font=dict(color=T["text"], family="Inter, sans-serif"),
        ),
        xaxis=dict(
            tickfont=dict(color=T["text_sec"]),
            title_font=dict(color=T["text"]),
            gridcolor=T["grid"],
            linecolor=T["border"],
            zerolinecolor=T["border"],
            automargin=True,
        ),
        yaxis=dict(
            tickfont=dict(color=T["text_sec"]),
            title_font=dict(color=T["text"]),
            gridcolor=T["grid"],
            linecolor=T["border"],
            zerolinecolor=T["border"],
            automargin=True,
        ),
        coloraxis_colorbar=dict(
            tickfont=dict(color=T["text_sec"]),
            title_font=dict(color=T["text"]),
        ),
    )
    return fig


def render_table(df: pd.DataFrame, T: dict) -> None:
    """Native interactive st.dataframe in Light Mode; crisp themed HTML table in Dark Mode."""
    if not T["is_dark"]:
        st.dataframe(df, width="stretch", hide_index=True)
    else:
        html_tbl = df.to_html(index=False, border=0, classes="themed-tbl", escape=True)
        st.markdown(f'<div class="themed-tbl-wrap">{html_tbl}</div>', unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def load_data():
    orders = pd.read_parquet(PROC / "orders_analytics.parquet")
    store_nights = pd.read_parquet(PROC / "store_nights.parquet")
    customers = pd.read_parquet(PROC / "dim_customers.parquet")
    stores = pd.read_parquet(PROC / "dim_stores.parquet")
    cancels = pd.read_parquet(PROC / "cancellations_agg.parquet")
    daily_city = pd.read_parquet(PROC / "daily_night_orders_city.parquet")
    dq_steps = pd.read_parquet(PROC / "dq_audit_summary.parquet")
    ar = json.loads((OUT / "analytics_results.json").read_text(encoding="utf-8"))
    dq = json.loads((OUT / "dq_audit.json").read_text(encoding="utf-8"))
    # Ensure consistent types for Streamlit filters
    orders["order_date_ist"] = pd.to_datetime(orders["order_date_ist"])
    store_nights["date_ist"] = pd.to_datetime(store_nights["date_ist"])
    daily_city["date_ist"] = pd.to_datetime(daily_city["date_ist"])
    return orders, store_nights, customers, stores, cancels, daily_city, dq_steps, ar, dq


def fmt_inr(val: float, dec: int = 0) -> str:
    sign = "−" if val < 0 else ""
    av = abs(val)
    if dec == 0:
        return f"{sign}₹{av:,.0f}"
    return f"{sign}₹{av:,.{dec}f}"


def fmt_inr_short(val: float) -> str:
    sign = "−" if val < 0 else ""
    av = abs(val)
    if av >= 1e7:
        return f"{sign}₹{av/1e7:.2f} Cr"
    if av >= 1e5:
        return f"{sign}₹{av/1e5:.2f} L"
    if av >= 1e3:
        return f"{sign}₹{av/1e3:.1f} K"
    return f"{sign}₹{av:.0f}"


def run_ask_the_data(question: str) -> tuple[str, str, pd.DataFrame | None]:
    """Deterministic, guardrailed natural-language -> read-only DuckDB SQL router."""
    q = question.strip().lower()
    if not q:
        return "Please enter a question about Zippto Night Owl.", "", None

    con = duckdb.connect(":memory:")
    p_orders = (PROC / "orders_analytics.parquet").as_posix()
    p_sn = (PROC / "store_nights.parquet").as_posix()
    p_cust = (PROC / "dim_customers.parquet").as_posix()
    p_dq = (PROC / "dq_audit_summary.parquet").as_posix()
    con.execute(f"CREATE VIEW orders AS SELECT * FROM read_parquet('{p_orders}')")
    con.execute(f"CREATE VIEW store_nights AS SELECT * FROM read_parquet('{p_sn}')")
    con.execute(f"CREATE VIEW customers AS SELECT * FROM read_parquet('{p_cust}')")
    con.execute(f"CREATE VIEW dq_steps AS SELECT * FROM read_parquet('{p_dq}')")

    rules = [
        (["worst city", "most negative", "losing most", "city margin", "city cm", "city profit",
          "worst night margin", "negative margin", "city has the worst"],
         "Post-launch night contribution margin by city (incl. full store-nights pool):",
         """WITH o AS (
                SELECT city, COUNT(*) AS night_orders, SUM(net_revenue) AS nr, SUM(rider_cost) AS rc, SUM(packaging_cost) AS pc
                FROM orders WHERE is_post_launch AND is_night GROUP BY 1
            ), sn AS (
                SELECT city, COUNT(*) AS store_nights, SUM(fixed_night_cost) AS fc FROM store_nights GROUP BY 1
            )
            SELECT o.city, o.night_orders, sn.store_nights,
                   ROUND((o.nr - o.rc - o.pc - sn.fc) / o.night_orders, 2) AS cm_per_order,
                   ROUND(o.nr - o.rc - o.pc - sn.fc, 2) AS total_night_cm
            FROM o JOIN sn ON o.city = sn.city ORDER BY cm_per_order ASC"""),
        (["worst store", "best store", "profitable store", "which store", "store margin", "store cm",
          "store-night", "breakeven", "break-even", "store is profitable"],
         "All 16 night-enabled stores ranked by night contribution margin per order:",
         """WITH o AS (
                SELECT store_id, COUNT(*) AS night_orders, SUM(net_revenue - rider_cost - packaging_cost) AS marg_cm
                FROM orders WHERE is_post_launch AND is_night GROUP BY 1
            ), sn AS (
                SELECT store_id, city, COUNT(*) AS store_nights, SUM(fixed_night_cost) AS fc FROM store_nights GROUP BY 1, 2
            )
            SELECT sn.store_id, sn.city, o.night_orders, ROUND(o.night_orders * 1.0 / sn.store_nights, 1) AS ord_per_night,
                   ROUND((o.marg_cm - sn.fc) / o.night_orders, 2) AS cm_per_order,
                   ROUND(2300.0 / (o.marg_cm / o.night_orders), 1) AS breakeven_ord_night
            FROM sn JOIN o ON sn.store_id = o.store_id ORDER BY cm_per_order ASC"""),
        (["net gmv", "rank", "revenue by city", "gmv by city", "top city"],
         "Net GMV (GMV minus refunds) by city since launch, ranked:",
         """SELECT city, COUNT(*) AS orders, ROUND(SUM(gmv), 2) AS gross_gmv,
                   ROUND(SUM(refund_amount), 2) AS refunds, ROUND(SUM(net_gmv), 2) AS net_gmv
            FROM orders WHERE is_post_launch GROUP BY 1 ORDER BY net_gmv DESC"""),
        (["novelty", "week by week", "weekly lift", "decay", "by week"],
         "Weekly A/B experiment performance (W9–W16) showing free-delivery lift decay:",
         """WITH u AS (SELECT experiment_group, COUNT(*) AS n_users FROM customers GROUP BY 1),
            w AS (
                SELECT week_num, experiment_group, COUNT(*) AS orders,
                       COUNT(DISTINCT customer_id) AS buyers, ROUND(AVG(contribution_margin), 2) AS cm_per_order
                FROM orders WHERE is_post_launch AND is_night GROUP BY 1, 2
            )
            SELECT w.week_num, w.experiment_group, w.orders,
                   ROUND(w.orders * 1.0 / u.n_users, 5) AS orders_per_user,
                   ROUND(100.0 * w.buyers / u.n_users, 2) AS conv_pct, w.cm_per_order
            FROM w JOIN u ON w.experiment_group = u.experiment_group ORDER BY 1, 2 DESC"""),
        (["experiment", "free delivery", "control", "lift", "a/b"],
         "Free delivery vs Control ITT comparison (night orders per assigned user, W9–W16):",
         """WITH u AS (
                SELECT c.customer_id, c.experiment_group, COUNT(o.order_id) AS n_ord,
                       COALESCE(SUM(o.contribution_margin), 0) AS n_cm
                FROM customers c LEFT JOIN orders o
                  ON c.customer_id = o.customer_id AND o.is_post_launch AND o.is_night
                GROUP BY 1, 2
            )
            SELECT experiment_group, COUNT(*) AS assigned_users, SUM(n_ord) AS night_orders,
                   ROUND(AVG(n_ord), 4) AS orders_per_user, ROUND(AVG(n_cm), 2) AS cm_per_assigned_user,
                   ROUND(100.0 * AVG(CASE WHEN n_ord >= 1 THEN 1.0 ELSE 0.0 END), 2) AS conversion_pct
            FROM u GROUP BY 1 ORDER BY 1 DESC"""),
        (["refund", "return"],
         "Refund rate (refunded GMV % and order %) by night vs day since launch:",
         """SELECT CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (Other)' END AS period,
                   COUNT(*) AS orders, COUNT(*) FILTER (WHERE is_refunded) AS refunded_orders,
                   ROUND(SUM(refund_amount), 2) AS refunded_gmv,
                   ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_gmv_pct
            FROM orders WHERE is_post_launch GROUP BY 1 ORDER BY 1 DESC"""),
        (["on-time", "on time", "sla", "late", "delay", "delivery time", "delivered minutes"],
         "On-time % and actual vs promised delivery minutes (notice 15m night vs 10m day SLA!):",
         """SELECT CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (Other)' END AS period,
                   COUNT(*) AS orders, ROUND(AVG(promised_minutes), 2) AS avg_promised_min,
                   ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
                   ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM orders WHERE is_post_launch GROUP BY 1 ORDER BY 1 DESC"""),
        (["repeat", "habit", "loyal", "retention"],
         "Night repeat rate among customers with >= 1 delivered night order since launch:",
         """WITH cn AS (
                SELECT customer_id, COUNT(*) AS n_ord FROM orders WHERE is_post_launch AND is_night GROUP BY 1
            )
            SELECT COUNT(*) AS night_customers, COUNT(*) FILTER (WHERE n_ord >= 2) AS repeat_customers,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE n_ord >= 2) / COUNT(*), 2) AS repeat_rate_pct,
                   ROUND(AVG(n_ord), 2) AS avg_orders_per_buyer
            FROM cn"""),
        (["promo", "night15", "save15", "discount", "coupon"],
         "Promo code unit economics since launch (15% off capped at ₹75):",
         """SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period, promo_code,
                   COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov, ROUND(AVG(discount), 2) AS avg_discount,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order
            FROM orders WHERE is_post_launch GROUP BY 1, 2 ORDER BY 1 DESC, 3 DESC"""),
        (["hour", "band", "time of day", "peak"],
         "Contribution margin & volume by hour band since launch:",
         """SELECT hour_band, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov,
                   ROUND(AVG(rider_cost), 2) AS rider_cost,
                   ROUND(AVG(allocated_night_store_cost), 2) AS store_cost,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                   ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM orders WHERE is_post_launch GROUP BY 1 ORDER BY 1"""),
        (["duplicate", "clean", "quality", "test order", "utc", "raw row", "how many delivered"],
         "ETL Data Quality reconciliation (340,249 raw -> 316,981 delivered):",
         "SELECT step_num, step_name, rows_after, rows_delta, notes FROM dq_steps ORDER BY step_num"),
        (["night vs day", "aov", "average order", "margin per order", "contribution margin", "profitable", "losing money"],
         "Night vs Day headline economics since launch (W9–W16):",
         """SELECT CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (Other)' END AS period,
                   COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov_gmv,
                   ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
                   ROUND(AVG(rider_cost + packaging_cost), 2) AS var_cost,
                   ROUND(AVG(allocated_night_store_cost), 2) AS night_store_cost,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                   ROUND(SUM(contribution_margin), 2) AS total_cm
            FROM orders WHERE is_post_launch GROUP BY 1 ORDER BY 1 DESC"""),
    ]

    for keywords, explanation, sql in rules:
        if any(k in q for k in keywords):
            df = con.execute(sql).fetchdf()
            con.close()
            return explanation, sql.strip(), df

    con.close()
    return (
        "I only answer questions backed by verified DuckDB SQL on this dataset (no guessing!). "
        "Try asking about: **worst city**, **best/worst store**, **net GMV rank**, **night vs day margin**, "
        "**experiment lift**, **weekly novelty decay**, **refund rate**, **on-time SLA**, **repeat rate**, "
        "**promo NIGHT15**, **hour bands**, or **data quality / duplicates**.",
        "",
        None,
    )


def main():
    orders, store_nights, customers, stores, cancels, daily_city, dq_steps, ar, dq = load_data()

    # Sidebar Theme Toggle + Filters
    mode_choice = st.sidebar.radio("Appearance", ["☀️ Light", "🌙 Dark"], horizontal=True, index=0)
    T = THEMES["dark" if "Dark" in mode_choice else "light"]
    inject_theme_css(T)

    # Hero Header
    st.markdown("""
    <div class="hero-bar">
        <h1>🌙 Zippto Night Owl — Unit Economics &amp; A/B Experiment Dashboard</h1>
        <p>Cleaned Star Schema (316,981 delivered orders · 16 Mon–Sun weeks · Aug 3 – Nov 22, 2026 IST) · Public Zero-Login Build</p>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar filters
    st.sidebar.header("Filters & What-If Controls")
    period_choice = st.sidebar.radio(
        "Time Period",
        ["Post-Launch (W9–W16)", "Pre-Launch (W1–W8)", "All 16 Weeks (W1–W16)"],
        index=0,
    )
    all_cities = sorted(stores["city"].unique().tolist())
    sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)

    band_order = ["00-03 Night", "06-11 Morning", "12-16 Afternoon", "17-21 Evening", "22-23 Late Evening"]
    sel_bands = st.sidebar.multiselect("Hour Band (IST)", band_order, default=band_order)

    if period_choice.startswith("Post"):
        wk_min, wk_max = 9, 16
    elif period_choice.startswith("Pre"):
        wk_min, wk_max = 1, 8
    else:
        wk_min, wk_max = 1, 16
    sel_weeks = st.sidebar.slider("Week Range", min_value=wk_min, max_value=wk_max, value=(wk_min, wk_max))

    sel_groups = st.sidebar.multiselect("Experiment Group", ["free_delivery", "control"], default=["free_delivery", "control"])

    with st.sidebar.expander("⚙️ Margin What-If Simulator", expanded=False):
        gm_pct = st.slider("Gross Margin on Goods (%)", 15.0, 30.0, 22.0, 0.5) / 100.0
        pkg_cost = st.slider("Packaging Cost / Order (₹)", 0.0, 15.0, 7.0, 0.5)
        night_store_cost = st.slider("Night Store Cost / Night (₹)", 0.0, 4000.0, 2300.0, 100.0)
        st.caption("Defaults match `cost_sheet.json` (22%, ₹7, ₹2,300).")
    st.sidebar.markdown("---")
    st.sidebar.caption("**Source:** DuckDB Star Schema → ZSTD Parquet  \n**QA:** 20/20 SQL checks · Q1–Q12 Pandas-verified  \n**Window:** W1–W16 (Mon Aug 3 – Sun Nov 22, 2026 IST)")

    if not sel_cities or not sel_bands or not sel_groups:
        st.warning("Select at least one City, Hour Band, and Experiment Group in the sidebar.")
        st.stop()

    # Apply filters & dynamic what-if economics
    mask = (
        orders["city"].isin(sel_cities)
        & orders["hour_band"].isin(sel_bands)
        & orders["week_num"].between(sel_weeks[0], sel_weeks[1])
        & orders["experiment_group"].isin(sel_groups)
    )
    df = orders.loc[mask].copy()
    if df.empty:
        st.info("No delivered orders match the current filter combination (e.g., 00–03 Night did not operate in W1–W8).")
        st.stop()

    # Recompute dynamic unit economics with What-If sliders
    df["dyn_net_rev"] = gm_pct * (df["gmv"] - df["discount"]) + df["delivery_fee"]
    # Scale allocated night store cost cleanly relative to baseline ₹2,300
    df["dyn_store_cost"] = df["allocated_night_store_cost"] * (night_store_cost / 2300.0)
    df["dyn_cm"] = df["dyn_net_rev"] - df["rider_cost"] - pkg_cost - df["dyn_store_cost"]

    # Check if full store-night pool applies (all experiment groups selected & post-launch night included)
    sn_f = store_nights[
        store_nights["city"].isin(sel_cities)
        & store_nights["week_num"].between(sel_weeks[0], sel_weeks[1])
    ]
    full_night_selected = ("00-03 Night" in sel_bands) and (len(sel_groups) == 2) and (not sn_f.empty)
    if full_night_selected and set(sel_bands) == {"00-03 Night"}:
        # Exact fixed cost pool (includes 0-order store-nights structurally!)
        exact_fixed_pool = float(len(sn_f) * night_store_cost)
        total_cm_kpi = float(df["dyn_net_rev"].sum() - df["rider_cost"].sum() - len(df) * pkg_cost - exact_fixed_pool)
        cm_per_order_kpi = total_cm_kpi / len(df)
    else:
        total_cm_kpi = float(df["dyn_cm"].sum())
        cm_per_order_kpi = total_cm_kpi / len(df)

    # Dynamic repeat rate on the filtered customer slice
    cust_ord_cnt = df.groupby("customer_id").size()
    repeat_rate = 100.0 * (cust_ord_cnt >= 2).mean() if len(cust_ord_cnt) else 0.0
    ontime_pct = 100.0 * df["is_on_time"].mean()
    net_gmv_tot = float(df["net_gmv"].sum())
    aov_gmv = float(df["gmv"].mean())

    # Top KPI Strip (6 required M5 metrics)
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Total Orders", f"{len(df):,}", f"{100*df['is_night'].mean():.1f}% night")
    k2.metric("Net GMV", fmt_inr_short(net_gmv_tot), f"Ref {100*df['refund_amount'].sum()/df['gmv'].sum():.2f}%")
    k3.metric("AOV (GMV)", fmt_inr(aov_gmv, 2), f"Disc {fmt_inr(df['discount'].mean(), 2)}")
    k4.metric("CM / Order", fmt_inr(cm_per_order_kpi, 2), f"Tot {fmt_inr_short(total_cm_kpi)}", delta_color="normal" if cm_per_order_kpi >= 0 else "inverse")
    k5.metric("Repeat Rate", f"{repeat_rate:.2f}%", f"{(cust_ord_cnt>=2).sum()/1000:.1f}K/{len(cust_ord_cnt)/1000:.1f}K")
    k6.metric("On-Time %", f"{ontime_pct:.2f}%", f"{df['delivered_minutes'].mean():.1f}/{df['promised_minutes'].mean():.1f}m")

    if len(sel_groups) == 1:
        st.caption(f"ℹ️ Filtered to `{sel_groups[0]}` only — fixed night-store cost (`{fmt_inr(night_store_cost)}/store-night`) is shown on an **order-allocated** basis (~₹70/night order). Switch back to both groups for exact city/store fixed-pool totals.")

    tabs = st.tabs([
        "📊 Overview",
        "🏪 Drill-Down",
        "🧪 Experiment",
        "📋 12 Qs & SQL",
        "✨ Bonus & Chat",
    ])

    # =========================================================================
    # TAB 1: OVERVIEW & MARGIN BRIDGE
    # =========================================================================
    with tabs[0]:
        c_left, c_right = st.columns([1.2, 1.0])
        with c_left:
            st.subheader("Contribution Margin Bridge")
            gm_goods = gm_pct * (df["gmv"].mean() - df["discount"].mean())
            fee = df["delivery_fee"].mean()
            nr = gm_goods + fee
            rc = -df["rider_cost"].mean()
            pc = -pkg_cost
            sc = -df["dyn_store_cost"].mean()
            cm_end = nr + rc + pc + sc
            wf = go.Figure(go.Waterfall(
                orientation="v",
                measure=["relative", "relative", "total", "relative", "relative", "relative", "total"],
                x=["22% Goods Margin" if gm_pct == 0.22 else f"{gm_pct*100:.1f}% Goods Margin",
                   "+ Delivery Fee", "Net Revenue", "− Rider Cost", "− Packaging", "− Night Store", "Contrib. Margin"],
                y=[gm_goods, fee, 0, rc, pc, sc, 0],
                text=[f"₹{gm_goods:.1f}", f"+₹{fee:.1f}", f"₹{nr:.1f}", f"−₹{abs(rc):.1f}", f"−₹{abs(pc):.1f}", f"−₹{abs(sc):.1f}", f"{fmt_inr(cm_end, 2)}"],
                textposition="outside",
                textfont={"color": T["text"]},
                connector={"line": {"color": T["text_sec"], "width": 1}},
                increasing={"marker": {"color": T["teal"]}},
                decreasing={"marker": {"color": T["coral"]}},
                totals={"marker": {"color": T["blue"] if cm_end >= 0 else T["coral"]}},
            ))
            wf.update_layout(height=390, margin=dict(l=20, r=20, t=25, b=72), yaxis_title="₹ per delivered order", showlegend=False)
            apply_plotly_theme(wf, T)
            st.plotly_chart(wf, width="stretch")

        with c_right:
            st.subheader("Net GMV by City")
            city_agg = df.groupby("city", as_index=False).agg(
                orders=("order_id", "count"),
                net_gmv=("net_gmv", "sum"),
                cm_per_order=("dyn_cm", "mean"),
                on_time_pct=("is_on_time", lambda s: 100 * s.mean()),
            ).sort_values("net_gmv", ascending=False)
            fig_c = px.bar(
                city_agg, x="city", y="net_gmv", color="cm_per_order",
                color_continuous_scale=[T["coral"], T["amber"], T["teal"]],
                text=city_agg["net_gmv"].map(fmt_inr_short),
                labels={"net_gmv": "Net GMV (₹)", "city": "City", "cm_per_order": "CM / Ord (₹)"},
            )
            fig_c.update_traces(textposition="outside", textfont_color=T["text"])
            fig_c.update_layout(height=390, margin=dict(l=20, r=20, t=25, b=62), xaxis_tickangle=-25, yaxis_title="Net GMV (₹)")
            apply_plotly_theme(fig_c, T)
            st.plotly_chart(fig_c, width="stretch")

        st.subheader("Weekly Trend — Orders & Contribution Margin / Order")
        wk = df.assign(period=np.where(df["is_night"], "Night (00–04)", "Day (Other)")).groupby(["week_num", "period"], as_index=False).agg(
            orders=("order_id", "count"),
            cm_per_order=("dyn_cm", "mean"),
            total_cm=("dyn_cm", "sum"),
        )
        col_w1, col_w2 = st.columns(2)
        with col_w1:
            fw1 = px.line(wk, x="week_num", y="orders", color="period", markers=True,
                          color_discrete_map={"Night (00–04)": T["amber"], "Day (Other)": T["line_control"]},
                          labels={"week_num": "Week", "orders": "Delivered Orders"}, title="Weekly Delivered Orders")
            fw1.update_layout(height=310, margin=dict(l=20, r=20, t=40, b=20))
            apply_plotly_theme(fw1, T)
            fw1.update_xaxes(dtick=1)
            st.plotly_chart(fw1, width="stretch")
        with col_w2:
            fw2 = px.line(wk, x="week_num", y="cm_per_order", color="period", markers=True,
                          color_discrete_map={"Night (00–04)": T["coral"], "Day (Other)": T["teal"]},
                          labels={"week_num": "Week", "cm_per_order": "CM / Order (₹)"}, title="Weekly CM / Order (₹)")
            fw2.add_hline(y=0, line_dash="dash", line_color=T["line_control"])
            fw2.update_layout(height=310, margin=dict(l=20, r=20, t=40, b=20))
            apply_plotly_theme(fw2, T)
            fw2.update_xaxes(dtick=1)
            st.plotly_chart(fw2, width="stretch")

    # =========================================================================
    # TAB 2: UNIT ECONOMICS & 3-LEVEL DRILL-DOWN (CITY -> STORE -> STORE-NIGHT)
    # =========================================================================
    with tabs[1]:
        st.subheader("City × Hour Band Contribution Margin Heatmap (₹/order)")
        hm = df.pivot_table(index="city", columns="hour_band", values="dyn_cm", aggfunc="mean")
        cols_present = [b for b in band_order if b in hm.columns]
        hm = hm[cols_present]
        fig_hm = px.imshow(
            hm, text_auto=".1f", aspect="auto",
            color_continuous_scale=[[0.0, T["coral"]], [0.28, T["amber"]], [1.0, T["teal"]]],
            labels=dict(x="Hour Band", y="City", color="CM / Ord (₹)"),
        )
        fig_hm.update_traces(textfont_color="#0F172A")
        fig_hm.update_layout(height=280, margin=dict(l=20, r=20, t=15, b=20))
        apply_plotly_theme(fig_hm, T)
        st.plotly_chart(fig_hm, width="stretch")

        st.markdown("---")
        st.subheader("Interactive Drill-Down: City → Store → Store-Night")
        nt_df = df[df["is_night"] & df["is_post_launch"]].copy()
        if nt_df.empty:
            st.info("Include `00-03 Night` and post-launch weeks (`W9–W16`) to drill into night-enabled stores & store-nights.")
        else:
            drill_city = st.selectbox("1️⃣ Select City to Inspect Stores", sorted(nt_df["city"].unique().tolist()))
            nt_c = nt_df[nt_df["city"] == drill_city]
            sn_c = sn_f[sn_f["city"] == drill_city]

            # Aggregate from store_nights FIRST so 0-order stores are never dropped!
            sn_agg = sn_c.groupby("store_id", as_index=False).agg(
                store_nights=("date_ist", "count"),
                zero_order_nights=("night_orders", lambda s: int((s == 0).sum())),
            )
            st_ord = nt_c.groupby("store_id", as_index=False).agg(
                night_orders=("order_id", "count"),
                aov=("gmv", "mean"),
                net_rev=("dyn_net_rev", "mean"),
                on_time_pct=("is_on_time", lambda s: 100 * s.mean()),
                sum_refund=("refund_amount", "sum"),
                sum_gmv=("gmv", "sum"),
                sum_marg_cm=("dyn_net_rev", lambda s: 0.0),
            )
            marg_map = nt_c.assign(_m=nt_c["dyn_net_rev"] - nt_c["rider_cost"] - pkg_cost).groupby("store_id")["_m"].mean()
            st_ord["marg_cm"] = st_ord["store_id"].map(marg_map)
            st_ord["refund_pct"] = np.where(st_ord["sum_gmv"] > 0, 100.0 * st_ord["sum_refund"] / st_ord["sum_gmv"], 0.0)
            st_tbl = sn_agg.merge(st_ord.drop(columns=["sum_refund", "sum_gmv", "sum_marg_cm"]), on="store_id", how="left")
            st_tbl["night_orders"] = st_tbl["night_orders"].fillna(0).astype(int)
            st_tbl["fixed_cost_total"] = st_tbl["store_nights"] * night_store_cost
            st_tbl["avg_ord_per_night"] = st_tbl["night_orders"] / st_tbl["store_nights"]
            st_tbl["cm_per_order"] = np.where(
                st_tbl["night_orders"] > 0,
                st_tbl["marg_cm"] - st_tbl["fixed_cost_total"] / st_tbl["night_orders"],
                np.nan,
            )
            st_tbl["breakeven_ord_night"] = np.where(st_tbl["marg_cm"] > 0, night_store_cost / st_tbl["marg_cm"], np.nan)
            st_tbl = st_tbl.sort_values("cm_per_order", na_position="first")

            render_table(
                st_tbl[["store_id", "night_orders", "store_nights", "zero_order_nights", "avg_ord_per_night", "aov", "marg_cm", "cm_per_order", "breakeven_ord_night", "on_time_pct", "refund_pct"]].round(2),
                T,
            )

            drill_store = st.selectbox("2️⃣ Select Store to Inspect Individual Store-Nights", st_tbl["store_id"].tolist())
            sn_s = sn_c[sn_c["store_id"] == drill_store].sort_values("date_ist").copy()
            be_val = float(st_tbl.loc[st_tbl["store_id"] == drill_store, "breakeven_ord_night"].iloc[0])
            fig_sn = px.bar(
                sn_s, x="date_ist", y="night_orders",
                color=sn_s["night_orders"] >= be_val,
                color_discrete_map={True: T["teal"], False: T["coral"]},
                labels={"date_ist": "Night Date (IST)", "night_orders": "Night Orders", "color": "≥ Breakeven"},
                title=f"Store {drill_store} ({drill_city}) — Daily Night Orders vs Breakeven ({be_val:.1f} ord/night)",
            )
            if np.isfinite(be_val):
                fig_sn.add_hline(y=be_val, line_dash="dash", line_color=T["line_control"], annotation_text=f"B/E {be_val:.1f}", annotation_font_color=T["text"])
            fig_sn.update_layout(height=320, margin=dict(l=20, r=20, t=40, b=20))
            apply_plotly_theme(fig_sn, T)
            st.plotly_chart(fig_sn, width="stretch")

        st.subheader("Promo Code Breakdown (Filtered View)")
        pr = df.assign(period=np.where(df["is_night"], "Night", "Day")).groupby(["period", "promo_code"], as_index=False).agg(
            orders=("order_id", "count"), aov=("gmv", "mean"), avg_discount=("discount", "mean"),
            avg_fee=("delivery_fee", "mean"), cm_per_order=("dyn_cm", "mean"),
        ).round(2)
        render_table(pr, T)

    # =========================================================================
    # TAB 3: EXPERIMENT READOUT (M4)
    # =========================================================================
    with tabs[2]:
        exp = ar["experiment"]
        itt = exp["itt_effects"]
        tr = exp["novelty_trend"]
        st.subheader("Free Delivery (₹0) vs Control (₹25) — Randomization & Headline Readout")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("SRM Check (50/50)", "PASS", f"p={exp['srm']['p_value']:.3f} (21.1K/20.9K)")
        c2.metric("Orders / User Lift", f"+{itt['night_orders_per_user']['rel_lift_pct']:.2f}%", "p < 0.001 (Q12 ITT)")
        c3.metric("W9 → W16 Lift", "36.6% → −0.03%", f"{tr['lift_slope_pp_per_week']:.2f} pp/wk, p=0.002")
        c4.metric("Night CM / User Δ", fmt_inr(itt["night_cm_per_user"]["diff"], 2), "−₹198.51/incr. ord", delta_color="inverse")

        st.warning("Honest caveat: 1 of 7 pre-launch balance checks (`pre_any_order_rate`: 86.82% vs 85.77%, `p = 0.0017`) differed slightly. Covariate-adjusted OLS gives `+0.09672` vs unadjusted `+0.09658` (`p = 1.6e-10`) — conclusion unchanged.")

        nov = pd.DataFrame(exp["weekly_novelty"])
        col_e1, col_e2 = st.columns(2)
        with col_e1:
            fig_n1 = go.Figure()
            fig_n1.add_trace(go.Scatter(x=[f"W{w}" for w in nov["week_num"]], y=nov["orders_per_user_free"], name="Free Delivery (₹0)", mode="lines+markers", line=dict(color=T["amber"], width=3)))
            fig_n1.add_trace(go.Scatter(x=[f"W{w}" for w in nov["week_num"]], y=nov["orders_per_user_ctrl"], name="Control (₹25)", mode="lines+markers", line=dict(color=T["line_control"], width=3)))
            fig_n1.update_layout(title="Weekly Night Orders / Assigned User", height=330, margin=dict(l=20, r=20, t=40, b=20), yaxis_title="Orders / User / Wk")
            apply_plotly_theme(fig_n1, T)
            st.plotly_chart(fig_n1, width="stretch")
        with col_e2:
            fig_n2 = px.bar(
                nov, x=[f"W{w}" for w in nov["week_num"]], y="orders_lift_pct",
                color=nov["orders_lift_pct"] >= 0,
                color_discrete_map={True: T["teal"], False: T["coral"]},
                text=nov["orders_lift_pct"].map(lambda v: f"{v:+.2f}%" if abs(v) < 0.2 else f"{v:+.1f}%"),
                labels={"x": "Week", "orders_lift_pct": "Lift vs Control (%)"},
                title="Weekly % Lift — Complete Novelty Decay by W16",
            )
            fig_n2.update_traces(textposition="outside", textfont_color=T["text"])
            fig_n2.add_hline(y=0, line_color=T["line_control"])
            fig_n2.update_layout(height=330, margin=dict(l=20, r=20, t=40, b=20), showlegend=False)
            apply_plotly_theme(fig_n2, T)
            st.plotly_chart(fig_n2, width="stretch")

        st.subheader("City-Level Heterogeneous Treatment Effects")
        hte_df = pd.DataFrame(exp["city_hte"]).round(3)
        render_table(hte_df, T)

        st.subheader("Cancellation Bias Check (from Silver Order Events)")
        render_table(pd.DataFrame(exp["cancellation_check"]), T)

    # =========================================================================
    # TAB 4: 12 BUSINESS QUESTIONS & EXACT SQL (M3)
    # =========================================================================
    with tabs[3]:
        st.subheader("Verified Answers to All 12 Business Questions (DuckDB SQL == Pandas)")
        q_rows = [
            {"#": qid, "Question": ar["questions_12"][qid]["question"], "Answer": ar["questions_12"][qid]["answer_text"]}
            for qid in [f"Q{i}" for i in range(1, 13)]
        ]
        render_table(pd.DataFrame(q_rows), T)
        st.markdown("#### Expandable SQL Queries (`sql/05_twelve_questions.sql`)")
        for qid in [f"Q{i}" for i in range(1, 13)]:
            qr = ar["questions_12"][qid]
            with st.expander(f"{qid}: {qr['question']} → {qr['answer_text']}"):
                st.code(qr["sql"], language="sql")

    # =========================================================================
    # TAB 5: BONUS (SPILLOVER, FORECAST, ASK-THE-DATA CHAT)
    # =========================================================================
    with tabs[4]:
        col_b1, col_b2 = st.columns([1.0, 1.35])
        with col_b1:
            st.subheader("Bonus 1: Daytime Spillover / Cannibalization")
            sp = ar["bonus_spillover"]
            st.markdown("**Causal DiD (Free − Control, post minus pre day orders):**")
            did_tbl = pd.DataFrame([
                {"Metric": "Day Orders Δ", "Diff": round(sp["did_day_orders"]["diff"], 4), "95% CI": f"[{sp['did_day_orders']['ci_95_low']:+.3f}, {sp['did_day_orders']['ci_95_high']:+.3f}]", "p-value": round(sp["did_day_orders"]["p_value"], 4)},
                {"Metric": "Evening (17–23) Δ", "Diff": round(sp["did_evening_17_23"]["diff"], 4), "95% CI": f"[{sp['did_evening_17_23']['ci_95_low']:+.3f}, {sp['did_evening_17_23']['ci_95_high']:+.3f}]", "p-value": round(sp["did_evening_17_23"]["p_value"], 4)},
                {"Metric": "Day GMV Δ (₹)", "Diff": round(sp["did_day_gmv"]["diff"], 2), "95% CI": f"[{sp['did_day_gmv']['ci_95_low']:+.2f}, {sp['did_day_gmv']['ci_95_high']:+.2f}]", "p-value": round(sp["did_day_gmv"]["p_value"], 4)},
                {"Metric": "Day CM Δ (₹)", "Diff": round(sp["did_day_cm"]["diff"], 2), "95% CI": f"[{sp['did_day_cm']['ci_95_low']:+.2f}, {sp['did_day_cm']['ci_95_high']:+.2f}]", "p-value": round(sp["did_day_cm"]["p_value"], 4)},
            ])
            render_table(did_tbl, T)
            st.caption("No statistically significant daytime habit lift (`p=0.125`) and no evening cannibalization (`p=0.072`). Observational comparison below is flagged for selection bias:")
            render_table(pd.DataFrame(sp["observational_confounded"]), T)

        with col_b2:
            st.subheader("Bonus 2: 4-Week Night Demand Forecast (W17–W20)")
            fc = ar["bonus_forecast"]
            fc_city = st.selectbox("Forecast Scope", ["All 4 Cities (Total)"] + all_cities)
            if fc_city == "All 4 Cities (Total)":
                act = pd.DataFrame(fc["actual_daily"])
                fdf = pd.DataFrame(fc["total_forecast_4w"])
                fig_f = go.Figure()
                fig_f.add_trace(go.Scatter(x=act["date_ist"], y=act["night_orders"], name="Actual (W9–W16)", line=dict(color=T["line_control"], width=2)))
                fig_f.add_trace(go.Scatter(x=fdf["date_ist"], y=fdf["forecast"], name="Forecast (Holt-Winters)", line=dict(color=T["teal"], dash="dash", width=2.2)))
                fig_f.add_trace(go.Scatter(x=list(fdf["date_ist"]) + list(fdf["date_ist"])[::-1], y=list(fdf["hi_95"]) + list(fdf["lo_95"])[::-1], fill="toself", fillcolor=T["pi_fill_95"], line=dict(color="rgba(0,0,0,0)"), name="95% PI"))
                fig_f.update_layout(height=300, margin=dict(l=20, r=20, t=20, b=20), yaxis_title="Daily Night Orders")
                apply_plotly_theme(fig_f, T)
                st.plotly_chart(fig_f, width="stretch")
                st.caption(f"Projected W17–W20: **{fc['total_forecast_4w_sum']:,.0f} orders** (95% PI: {fc['total_forecast_4w_lo95_sum']:,.0f}–{fc['total_forecast_4w_hi95_sum']:,.0f}) | Holdout MAPE: **{fc['backtest_metrics']['holt_winters_add_7']['mape_pct']:.2f}%** | Status-quo 4-wk CM: **{fmt_inr(fc['projected_night_cm_4w_total'])}**")
            else:
                act_c = daily_city[daily_city["city"] == fc_city].sort_values("date_ist")
                cf_obj = fc["city_forecasts"][fc_city]
                fdf_c = pd.DataFrame(cf_obj["daily"])
                fig_f = go.Figure()
                fig_f.add_trace(go.Scatter(x=act_c["date_ist"], y=act_c["night_orders"], name="Actual", line=dict(color=T["line_control"], width=2)))
                fig_f.add_trace(go.Scatter(x=fdf_c["date_ist"], y=fdf_c["forecast"], name="Forecast", line=dict(color=T["teal"], dash="dash", width=2.2)))
                fig_f.add_trace(go.Scatter(x=list(fdf_c["date_ist"]) + list(fdf_c["date_ist"])[::-1], y=list(fdf_c["hi_80"]) + list(fdf_c["lo_80"])[::-1], fill="toself", fillcolor=T["pi_fill_80"], line=dict(color="rgba(0,0,0,0)"), name="80% PI"))
                fig_f.update_layout(height=300, margin=dict(l=20, r=20, t=20, b=20), yaxis_title="Daily Night Orders")
                apply_plotly_theme(fig_f, T)
                st.plotly_chart(fig_f, width="stretch")
                st.caption(f"{fc_city} W17–W20: **{cf_obj['total_4w_orders']:,.0f} orders** ({cf_obj['avg_daily']:.1f}/night) | Projected 4-wk CM: **{fmt_inr(fc['projected_night_cm_4w_by_city'][fc_city])}**")

        st.markdown("---")
        st.subheader("Bonus 3: Ask the Data (Deterministic Read-Only DuckDB SQL Chat)")
        st.caption("No paid API key needed — every answer runs live SQL on the cleaned Parquet layer and shows the exact query.")
        sample_qs = [
            "Which city has the worst night margin?",
            "Show me the weekly novelty decay",
            "Which store is profitable at night?",
            "Compare refund rate night vs day",
            "What is the NIGHT15 promo margin?",
        ]
        scols = st.columns(len(sample_qs))
        clicked_q = None
        for col, sq in zip(scols, sample_qs):
            if col.button(sq, width="stretch"):
                clicked_q = sq

        if "chat_history" not in st.session_state:
            st.session_state.chat_history = []

        user_q = st.chat_input("Ask about Zippto Night Owl (e.g. 'worst city', 'breakeven stores', 'experiment lift', 'duplicates')...")
        active_q = clicked_q or user_q
        if active_q:
            expl, sql_used, res_df = run_ask_the_data(active_q)
            st.session_state.chat_history.append({"q": active_q, "expl": expl, "sql": sql_used, "df": res_df})

        for msg in reversed(st.session_state.chat_history[-5:]):
            with st.chat_message("user"):
                st.write(msg["q"])
            with st.chat_message("assistant"):
                st.markdown(msg["expl"])
                if msg["df"] is not None:
                    render_table(msg["df"], T)
                if msg["sql"]:
                    with st.expander("Executed SQL"):
                        st.code(msg["sql"], language="sql")


if __name__ == "__main__":
    main()
