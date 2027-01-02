"""Shared page header: design-system CSS and per-page activity tracking.

Call ``render_page_header(current="Yield Curve")`` near the top of every
page (after ``set_page_config`` and the password gate). Navigation itself is
Streamlit's sidebar, built in dashboard/nav.py — this module no longer draws
a top navigation strip.
"""

import streamlit as st


def _sections():
    """(label, url, emoji) for every page — kept for older imports."""
    from dashboard.nav import ALL_PAGES
    return [("Home", "/", "")] + [
        (p.title, f"/{p.url_path}", "") for p in ALL_PAGES if p.url_path
    ]


def inject_global_css() -> None:
    """Inject the design-system CSS tokens + Inter font on every page.

    This mirrors the block in dashboard/Home.py so that every page picks
    up the same blue palette, typography, and component styling — not
    just the Home page. Streamlit reruns each page in its own process,
    so each page must inject the styles itself.
    """
    st.markdown(
        """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
    :root {
        --c-bg-0:   #070d18;
        --c-bg-1:   #0d1829;
        --c-bg-2:   #14233b;
        --c-bg-3:   #1d3152;
        --c-line:   #1a2a45;
        --mono: 'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, monospace;
        --c-accent: #4fc3f7;
        --c-accent-soft: rgba(79, 195, 247, 0.14);
        --c-text-1: #e8eef9;
        --c-text-2: #94a8c9;
        --c-text-3: #6a7e9e;
        --c-success: #4ade80;
        --c-danger:  #f87171;
        --c-warning: #fbbf24;
        --shadow-1: 0 1px 2px rgba(0,0,0,0.10);
        --shadow-2: 0 4px 14px rgba(0,0,0,0.18);
        --shadow-3: 0 12px 32px rgba(0,0,0,0.28);
        --r-sm: 2px;
        --r-md: 3px;
        --r-lg: 4px;
    }
    html, body, [class*="css"], .stApp, .stMarkdown, .stTextInput, .stSelectbox,
    .stButton, button, input, textarea, select {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
        font-feature-settings: 'cv11', 'ss01';
        -webkit-font-smoothing: antialiased;
    }
    h1 {
        color: var(--c-text-1) !important;
        font-weight: 700 !important;
        font-size: 32px !important;
        letter-spacing: -0.02em !important;
        line-height: 1.15 !important;
        margin-bottom: 4px !important;
    }
    h2 {
        color: var(--c-text-1) !important;
        font-weight: 600 !important;
        font-size: 22px !important;
        letter-spacing: -0.015em !important;
        line-height: 1.2 !important;
    }
    h3, .stSubheader {
        color: var(--c-text-1) !important;
        font-weight: 600 !important;
        font-size: 17px !important;
        letter-spacing: -0.01em !important;
        line-height: 1.3 !important;
    }
    p, .stMarkdown { color: var(--c-text-1); line-height: 1.55; }
    .stCaption, [data-testid="stCaptionContainer"] { color: var(--c-text-3) !important; font-size: 12px !important; }

    .stApp { background: var(--c-bg-0); }
    [data-testid="stHeader"] { background: rgba(10, 22, 40, 0.80); backdrop-filter: blur(8px); }
    [data-testid="stAppViewContainer"] > .main { background: var(--c-bg-0); }
    [data-testid="block-container"] { padding-top: 24px !important; padding-bottom: 32px !important; }
    /* Streamlit 1.4x+ renamed the main container; without this the page opens on ~6rem of empty space */
    [data-testid="stMainBlockContainer"] { padding-top: 3.6rem !important; padding-bottom: 32px !important; }

    [data-testid="stSidebar"] {
        background: var(--c-bg-1);
        border-right: none;
        box-shadow: var(--shadow-2);
    }
    [data-testid="stSidebar"] .stMarkdown,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] p { color: var(--c-text-2) !important; }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 { color: var(--c-text-1) !important; font-size: 15px !important; }

    [data-testid="stMetric"] {
        background: var(--c-bg-1);
        border: none;
        border-radius: var(--r-lg);
        padding: 16px 18px;
        box-shadow: var(--shadow-1);
        transition: background 0.18s ease, box-shadow 0.18s ease;
    }
    [data-testid="stMetric"]:hover {
        background: var(--c-bg-2);
        box-shadow: var(--shadow-2);
    }
    [data-testid="stMetric"] [data-testid="stMetricValue"] {
        color: var(--c-text-1) !important;
        font-weight: 600 !important;
        font-size: 26px !important;
        letter-spacing: -0.015em !important;
    }
    [data-testid="stMetric"] [data-testid="stMetricLabel"] {
        color: var(--c-text-2) !important;
        font-size: 11px !important;
        font-weight: 500 !important;
        text-transform: uppercase;
        letter-spacing: 0.06em;
    }

    .section-header {
        font-size: 11px; font-weight: 700; color: var(--c-accent);
        text-transform: uppercase; letter-spacing: 0.12em; margin-bottom: 12px;
    }

    .stTabs [data-baseweb="tab-list"] {
        background: var(--c-bg-1);
        border-radius: var(--r-md);
        padding: 4px;
        gap: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        color: var(--c-text-2);
        border-radius: var(--r-sm);
        padding: 8px 16px;
        transition: all 0.15s ease;
    }
    .stTabs [data-baseweb="tab"]:hover { color: var(--c-text-1); background: var(--c-bg-2); }
    .stTabs [aria-selected="true"] {
        background: var(--c-bg-3) !important;
        color: var(--c-text-1) !important;
    }

    .stDataFrame, [data-testid="stDataFrame"] {
        background: var(--c-bg-1);
        border-radius: var(--r-md);
        border: none;
    }

    div[data-baseweb="select"] > div,
    .stTextInput > div > div > input,
    .stNumberInput > div > div > input,
    .stTextArea textarea,
    .stDateInput > div > div > input {
        background: var(--c-bg-1) !important;
        border: 1px solid transparent !important;
        border-radius: var(--r-md) !important;
        color: var(--c-text-1) !important;
        transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }
    div[data-baseweb="select"] > div:hover,
    .stTextInput > div > div > input:hover { background: var(--c-bg-2) !important; }
    .stTextInput > div > div > input:focus,
    .stNumberInput > div > div > input:focus,
    .stTextArea textarea:focus,
    .stDateInput > div > div > input:focus {
        border-color: var(--c-accent) !important;
        box-shadow: 0 0 0 3px var(--c-accent-soft) !important;
        outline: none;
    }

    .stButton > button,
    .stDownloadButton > button,
    .stFormSubmitButton > button {
        background: transparent;
        color: var(--c-text-1);
        border: 1px solid var(--c-bg-3);
        border-radius: var(--r-md);
        padding: 9px 18px;
        font-weight: 500;
        transition: all 0.15s ease;
    }
    .stButton > button:hover,
    .stDownloadButton > button:hover,
    .stFormSubmitButton > button:hover {
        background: var(--c-bg-2);
        border-color: var(--c-accent);
        color: #ffffff;
    }
    .stButton > button:active,
    .stDownloadButton > button:active,
    .stFormSubmitButton > button:active {
        background: var(--c-bg-3);
        transform: translateY(1px);
    }
    .stButton > button:disabled,
    .stDownloadButton > button:disabled,
    .stFormSubmitButton > button:disabled {
        background: transparent !important;
        border-color: var(--c-bg-1) !important;
        color: var(--c-text-3) !important;
        cursor: not-allowed;
    }
    .stButton > button[kind="primary"],
    .stFormSubmitButton > button[kind="primaryFormSubmit"],
    .stFormSubmitButton > button[kind="primary"] {
        background: var(--c-accent);
        color: var(--c-bg-0);
        border: 1px solid var(--c-accent);
        font-weight: 600;
        box-shadow: var(--shadow-1);
    }
    .stButton > button[kind="primary"]:hover,
    .stFormSubmitButton > button[kind="primaryFormSubmit"]:hover,
    .stFormSubmitButton > button[kind="primary"]:hover {
        background: #81d4fa;
        border-color: #81d4fa;
        color: var(--c-bg-0);
        box-shadow: var(--shadow-2);
    }
    .stButton > button[kind="primary"]:active,
    .stFormSubmitButton > button[kind="primaryFormSubmit"]:active,
    .stFormSubmitButton > button[kind="primary"]:active { transform: translateY(1px); }
    /* The global p colour otherwise turns primary button labels pale */
    .stButton > button[kind="primary"] p,
    .stFormSubmitButton > button[kind="primaryFormSubmit"] p { color: var(--c-bg-0) !important; font-weight: 600; }

    hr, [data-testid="stDivider"] { border-color: var(--c-bg-1) !important; opacity: 0.6; }
    [data-testid="stAlert"] { border-radius: var(--r-md); border: none; }
    .js-plotly-plot, .plot-container { background: transparent !important; }

    @keyframes mm-fade-in {
        from { opacity: 0; transform: translateY(4px); }
        to   { opacity: 1; transform: translateY(0); }
    }
    [data-testid="stMetric"], [data-testid="stDataFrame"] { animation: none; }

    /* ── Desk standard (Dec 2026): dense, flat and numeric. A working screen, not a landing page:
       small type, tabular figures in a monospace face, hairline borders instead of shadows, square corners,
       and the page starting at the top of the window. Everything above still applies; this block tightens it. */
    [data-testid="stMainBlockContainer"] { padding: 1.5rem 1.4rem 1.6rem !important; max-width: 100% !important; }
    [data-testid="stHeader"] { background: rgba(7, 13, 24, 0.85); height: 2.4rem; }
    [data-testid="stVerticalBlock"] { gap: 0.6rem; }
    [data-testid="stHorizontalBlock"] { gap: 0.6rem; }
    h1 { font-size: 20px !important; font-weight: 600 !important; letter-spacing: 0 !important; line-height: 1.35 !important; padding: 0 0 4px !important; margin: 0 !important; }
    h2 { font-size: 15px !important; font-weight: 600 !important; letter-spacing: 0 !important; padding: 6px 0 2px !important; }
    h3, .stSubheader {
        font-size: 11px !important; font-weight: 600 !important; text-transform: uppercase; letter-spacing: 0.1em !important;
        color: var(--c-text-2) !important; padding: 10px 0 4px !important; border-bottom: 1px solid var(--c-line); margin-bottom: 4px !important;
    }
    p, .stMarkdown { font-size: 13.5px; line-height: 1.5; }
    .stCaption, [data-testid="stCaptionContainer"] { font-size: 11.5px !important; line-height: 1.45 !important; }
    [data-testid="stMetric"] {
        background: var(--c-bg-1); border: 1px solid var(--c-line); border-radius: var(--r-md);
        padding: 7px 10px 8px; box-shadow: none; transition: none;
    }
    [data-testid="stMetric"]:hover { background: var(--c-bg-1); box-shadow: none; border-color: var(--c-bg-3); }
    [data-testid="stMetric"] [data-testid="stMetricValue"] {
        font-family: var(--mono) !important; font-variant-numeric: tabular-nums; font-size: 18px !important; font-weight: 500 !important;
        letter-spacing: 0 !important; line-height: 1.25 !important;
    }
    [data-testid="stMetric"] [data-testid="stMetricLabel"] { font-size: 10px !important; letter-spacing: 0.08em; min-height: 0 !important; }
    [data-testid="stMetric"] [data-testid="stMetricLabel"] p { font-size: 10px !important; }
    [data-testid="stMetric"] [data-testid="stMetricDelta"] { font-family: var(--mono) !important; font-size: 11px !important; font-variant-numeric: tabular-nums; }
    [data-testid="stSidebar"] { background: var(--c-bg-1); border-right: 1px solid var(--c-line); box-shadow: none; }
    [data-testid="stSidebarNavLink"] { padding: 1px 8px !important; margin: 0 !important; min-height: 0 !important; line-height: 1.5 !important; border-radius: var(--r-sm) !important; }
    [data-testid="stSidebarNavLink"] span { font-size: 12.5px !important; line-height: 1.6 !important; }
    [data-testid="stSidebarNavItems"] { gap: 0 !important; }
    [data-testid="stSidebarNavItems"] li { margin: 0 !important; }
    [data-testid="stSidebarNavItems"] header, [data-testid="stNavSectionHeader"] { font-size: 10px !important; letter-spacing: 0.12em; padding-top: 10px !important; }
    [data-testid="stSidebarNavLink"][aria-current="page"] { background: var(--c-bg-3) !important; box-shadow: inset 2px 0 0 var(--c-accent); }
    .stTabs [data-baseweb="tab-list"] { background: transparent; border-bottom: 1px solid var(--c-line); border-radius: 0; padding: 0; gap: 0; }
    .stTabs [data-baseweb="tab"] { padding: 5px 12px; font-size: 12.5px; border-radius: 0; height: auto; }
    .stTabs [aria-selected="true"] { background: transparent !important; box-shadow: inset 0 -2px 0 var(--c-accent); }
    .stDataFrame, [data-testid="stDataFrame"] { border: 1px solid var(--c-line); border-radius: var(--r-md); }
    div[data-baseweb="select"] > div, .stTextInput > div > div > input, .stNumberInput > div > div > input,
    .stTextArea textarea, .stDateInput > div > div > input { border: 1px solid var(--c-line) !important; font-size: 13px !important; min-height: 0 !important; }
    .stTextInput > div > div > input, .stNumberInput > div > div > input { font-family: var(--mono) !important; padding: 6px 9px !important; }
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button { padding: 5px 12px; font-size: 12.5px; min-height: 0; border-color: var(--c-line); }
    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] { box-shadow: none; }
    [data-testid="stAlert"] { border-radius: var(--r-md); border: 1px solid var(--c-line); padding: 8px 12px; font-size: 13px; }
    [data-testid="stExpander"] details { border: 1px solid var(--c-line) !important; border-radius: var(--r-md) !important; background: transparent; }
    [data-testid="stExpander"] summary { padding: 6px 10px !important; font-size: 12.5px; }
    hr, [data-testid="stDivider"] { border-color: var(--c-line) !important; opacity: 1; margin: 6px 0 !important; }
    /* A ticker strip and a key-figure grid that wrap to the width they are given (st.metric truncates in a narrow column) */
    .mm-ticker { display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 4px; }
    .mm-ticker .t { display: flex; align-items: baseline; gap: 8px; background: var(--c-bg-1); border: 1px solid var(--c-line); border-radius: var(--r-md); padding: 4px 9px; white-space: nowrap; }
    .mm-ticker .l { font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--c-text-2); }
    .mm-ticker .v { font-family: var(--mono); font-size: 13.5px; font-variant-numeric: tabular-nums; color: var(--c-text-1); }
    .mm-ticker .d, .mm-kv .d { font-family: var(--mono); font-size: 11.5px; font-variant-numeric: tabular-nums; }
    .mm-up { color: var(--c-danger); } .mm-dn { color: var(--c-success); } .mm-flat { color: var(--c-text-3); }
    .mm-kv { display: grid; grid-template-columns: repeat(auto-fit, minmax(96px, 1fr)); gap: 6px; margin: 2px 0 6px; }
    .mm-kv .k { background: var(--c-bg-1); border: 1px solid var(--c-line); border-radius: var(--r-md); padding: 5px 9px 6px; min-width: 0; }
    .mm-kv .l { font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--c-text-2); white-space: nowrap; }
    .mm-kv .v { font-family: var(--mono); font-size: 15px; font-variant-numeric: tabular-nums; color: var(--c-text-1); white-space: nowrap; }
    code, kbd { font-family: var(--mono) !important; font-size: 11.5px !important; background: var(--c-bg-2) !important; color: var(--c-text-2) !important; border-radius: 2px; padding: 1px 5px; }
</style>
        """,
        unsafe_allow_html=True,
    )


def _inject_mobile_css() -> None:
    """Responsive tweaks for narrow viewports (phones, narrow embeds).

    Streamlit's defaults are loosely responsive but tend to render the
    multi-column layouts and chart cards too cramped on phones.  This pass:
      • shrinks page paddings + heading sizes <768px
      • forces st.columns to stack <600px (Streamlit's [data-testid='stColumn']
        sets each column to flex:1 — we override to flex:1 1 100%)
      • reduces metric/dataframe paddings on phones
    """
    st.markdown(
        """
        <style>
        /* === Tablet & smaller (<= 1024px) ===================================== */
        @media (max-width: 1024px) {
            section.main .block-container, [data-testid="stMainBlockContainer"] { padding: 1rem 1rem 4rem !important; }
        }

        /* === Mobile (<= 768px) =============================================== */
        @media (max-width: 768px) {
            section.main .block-container, [data-testid="stMainBlockContainer"] { padding: 0.75rem 0.75rem 4rem !important; }
            h1 { font-size: 1.5rem !important; }
            h2 { font-size: 1.2rem !important; }
            h3 { font-size: 1.05rem !important; }

            /* Stack columns instead of squeezing them */
            div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
                flex: 1 1 100% !important;
                min-width: 100% !important;
            }

            /* Tighter metric padding */
            div[data-testid="stMetric"] { padding: 4px 6px !important; }
            div[data-testid="stMetricValue"] { font-size: 1.3rem !important; }

            /* Sidebar: keep collapsed by default on mobile */
            section[data-testid="stSidebar"] { width: 220px !important; }

            /* Plotly: shrink margins so charts use the narrow width */
            .js-plotly-plot .plotly { font-size: 10px !important; }
        }

        /* === Narrow phones (<= 480px) ======================================== */
        @media (max-width: 480px) {
            section.main .block-container, [data-testid="stMainBlockContainer"] { padding: 0.5rem 0.5rem 3rem !important; }
            h1 { font-size: 1.25rem !important; }
            /* Hide emoji-only labels to save horizontal space */
            div[data-testid="stDataFrame"] { font-size: 11px !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


_SIDEBAR_CSS = """
<style>
/* Sidebar navigation: section headers, links, active page */
[data-testid="stSidebarNav"] { padding-top: 4px; }
[data-testid="stNavSectionHeader"] {
    color: var(--c-text-3, #6a7e9e) !important;
    font-size: 11px !important; font-weight: 600 !important;
    letter-spacing: 0.08em; text-transform: uppercase;
    margin-top: 10px;
}
[data-testid="stSidebarNavLink"] { border-radius: 6px; }
[data-testid="stSidebarNavLink"] span { font-size: 13.5px; }
[data-testid="stSidebarNavLink"][aria-current="page"],
[data-testid="stSidebarNavLink"].active {
    background: var(--c-bg-3, #233e6e) !important;
}
[data-testid="stSidebarNavSeparator"] { border-color: var(--c-bg-2, #1a3056) !important; }
[data-testid="stSidebarHeader"] img[data-testid="stSidebarLogo"],
[data-testid="stLogo"] { height: 2.1rem !important; }

/* Small uppercase labels used by the sidebar controls */
.mm-side-label {
    color: var(--c-text-3, #6a7e9e); font-size: 11px; font-weight: 600;
    letter-spacing: 0.08em; text-transform: uppercase; margin: 6px 0 2px;
}
.mm-side-user { color: var(--c-text-2, #94a8c9); font-size: 13px; line-height: 1.35; }
.mm-side-user b { color: var(--c-text-1, #e8eef9); font-weight: 600; }
.mm-side-role {
    display: inline-block; margin-left: 6px; padding: 1px 7px;
    border-radius: 10px; font-size: 10.5px; font-weight: 600;
    background: var(--c-accent-soft, rgba(79,195,247,0.14));
    color: var(--c-accent, #4fc3f7); letter-spacing: 0.03em;
}
</style>
"""


def render_page_header(current: str = "Home") -> None:
    """Inject the shared CSS and log the page view.

    Args:
        current: name of the current page, used for activity tracking.
    """
    inject_global_css()
    _inject_mobile_css()
    st.markdown(_SIDEBAR_CSS, unsafe_allow_html=True)

    # ── Activity tracking — log this page-view for the authenticated beta
    # user, if any. Silently no-ops for anonymous or admin sessions so we
    # don't pollute the activity log with admin browsing.
    try:
        who = st.session_state.get("site_user_email") or st.session_state.get("site_user")
        if who and not st.session_state.get("site_admin"):
            from dashboard.components.beta_users import log_activity
            role = st.session_state.get("site_role")
            log_activity(who, current, action="view", extra={"role": role} if role else None)
    except Exception:
        # Tracking must never break a page render.
        pass

    # ── Clicks and mouse movement, for the same signed-in users
    # (dashboard/components/tracker.py). Off with TRACKER_ENABLED = "false".
    try:
        from dashboard.components.tracker import track
        track(current)
    except Exception:
        pass

    # ── Professional pages carry a ★ strip (dashboard/components/professional.py).
    # While the plan is in preview that is all that happens. Once its gate is
    # on, a reader below Professional gets the paywall here and the page stops.
    blocked = False
    try:
        from dashboard.components.professional import render_professional_marker
        blocked = render_professional_marker(current)
    except Exception:
        blocked = False
    if blocked:
        st.stop()


# Older name, kept so existing imports keep working.
_inject_global_css = inject_global_css


def __getattr__(name):
    # SECTIONS used to be a module constant; build it on demand now.
    if name == "SECTIONS":
        return _sections()
    raise AttributeError(name)
