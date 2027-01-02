"""Sidebar navigation: the single list of pages, their sections and who sees them.

dashboard/Home.py is the app's entry point and calls ``build_navigation()``
on every run. That registers every page with Streamlit (so direct links and
``st.switch_page`` keep working) and decides what the sidebar lists:

  • signed out        — no sidebar at all; the sign-in screen offers the
                        Beta Signup and Subscribe pages as buttons
  • single-page login — no sidebar; the user only has the one page
  • viewer / beta     — every client section
  • admin             — client sections plus Publishing and Admin

Pages live in dashboard/views/, not dashboard/pages/: a folder called
"pages" next to Home.py switches Streamlit into its old automatic mode,
which ignores the sections and visibility set here.

To add a page, add one NavPage line to the right section below. The URL is
the file name without its number prefix (views/01_Yield_Curve.py →
/Yield_Curve), so existing links and bookmarks keep working.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from dashboard.components.professional import starred

ASSETS = Path(__file__).parent.parent / "assets"

# Who sees a page in the sidebar. Every page stays registered regardless,
# so the page's own gate (password_gate / is_admin) still decides access.
CLIENT = "client"   # signed-in viewers, beta testers and admin
ADMIN = "admin"     # admin only
HIDDEN = "hidden"   # never listed (reached by button or link)


@dataclass(frozen=True)
class NavPage:
    file: str     # relative to dashboard/, e.g. "views/01_Yield_Curve.py"
    title: str
    icon: str
    show: str = CLIENT

    @property
    def slug(self) -> str:
        """File stem, e.g. '01_Yield_Curve' — what password_gate locks to."""
        return Path(self.file).stem

    @property
    def url_path(self) -> str:
        stem = self.slug
        head, _, tail = stem.partition("_")
        return tail if head.isdigit() and tail else stem


HOME = NavPage("views/00_Home.py", "Home", ":material/home:")
BETA_SIGNUP = NavPage("views/50_Beta_Signup.py", "Beta Signup", ":material/how_to_reg:", HIDDEN)
SUBSCRIBE = NavPage("views/52_Subscribe.py", "Subscribe", ":material/workspace_premium:", HIDDEN)

SECTIONS: list[tuple[str, list[NavPage]]] = [
    ("", [HOME]),
    ("Desk", [
        NavPage("views/70_Desk_Monitor.py",    "Desk Monitor",    ":material/monitor:"),
        NavPage("views/71_Meeting_Pricing.py", "Meeting Pricing", ":material/account_balance:"),
        NavPage("views/72_Swaps.py",           "Swaps",           ":material/swap_horiz:"),
        NavPage("views/73_Futures_Basis.py",   "Futures Basis",   ":material/balance:"),
        NavPage("views/74_Rich_Cheap.py",      "Rich / Cheap",    ":material/target:"),
        NavPage("views/75_My_Alerts.py",       "My Alerts",       ":material/notifications_active:"),
        NavPage("views/77_Economics.py",       "Economics",       ":material/newspaper:",            ADMIN),
    ]),
    ("Markets", [
        NavPage("views/41_Morning.py",            "Morning Briefing", ":material/wb_twilight:"),
        NavPage("views/43_What_Changed.py",       "What Changed",     ":material/difference:"),
        NavPage("views/42_Watchlist.py",          "Watchlist",        ":material/bookmark:"),
        NavPage("views/01_Yield_Curve.py",        "Yield Curve",      ":material/show_chart:"),
        NavPage("views/20_Global_Curves.py",      "Global Curves",    ":material/public:"),
        NavPage("views/02_Spreads.py",            "Spreads",          ":material/stacked_line_chart:"),
        NavPage("views/17_Real_Rates.py",         "Real Rates",       ":material/percent:"),
        NavPage("views/39_Bond_Futures.py",       "Bond Futures",     ":material/candlestick_chart:"),
        NavPage("views/28_FX_Overlay.py",         "FX Overlay",       ":material/currency_exchange:"),
        NavPage("views/18_Cross_Asset.py",        "Cross-Asset",      ":material/hub:"),
        NavPage("views/29_Vol_Scorecard.py",      "Vol Scorecard",    ":material/speed:"),
        NavPage("views/38_Global_Inflation.py",   "Global Inflation", ":material/trending_up:"),
        NavPage("views/37_Global_Macro.py",       "Global Macro",     ":material/language:"),
    ]),
    ("Analytics", [
        NavPage("views/06_Analysis.py",            "Scanner & Analysis",  ":material/radar:"),
        NavPage("views/03_Regression.py",          "Regression",          ":material/scatter_plot:"),
        NavPage("views/04_PCA.py",                 "PCA",                 ":material/stacked_bar_chart:"),
        NavPage("views/44_PCA_Backtest.py",        "PCA Backtest",        ":material/history:"),
        NavPage("views/05_Correlation.py",         "Correlation",         ":material/grid_on:"),
        NavPage("views/07_Vol_Surface.py",         "Vol Surface",         ":material/waves:"),
        NavPage("views/27_Regime.py",              "Regime",              ":material/explore:"),
        NavPage("views/34_Trade_Decomposition.py", "Trade Decomposition", ":material/waterfall_chart:"),
    ]),
    ("Trading", [
        NavPage("views/25_Trade_Builder.py",          "Trade Builder",          ":material/construction:"),
        NavPage("views/24_Backtester.py",             "Backtester",             ":material/science:"),
        NavPage("views/08_Trade_Tracker.py",          "Trade Tracker",          ":material/receipt_long:"),
        NavPage("views/19_Trade_of_the_Week.py",      "Trade of the Week",      ":material/star:"),
        NavPage("views/49_Substack_Trade_Tracker.py", "Substack Trade Tracker", ":material/fact_check:"),
        NavPage("views/16_Substack_Models.py",        "Substack Models",        ":material/model_training:"),
        NavPage("views/35_Performance.py",            "Performance",            ":material/emoji_events:"),
        NavPage("views/36_Trade_Journal.py",          "Trade Journal",          ":material/menu_book:", ADMIN),
    ]),
    ("Calendar & Flows", [
        NavPage("views/32_Rates_Calendar.py",  "Rates Calendar",  ":material/calendar_month:"),
        NavPage("views/33_Auction_Tracker.py", "Auctions",        ":material/gavel:"),
        NavPage("views/09_CTA_Positioning.py", "CTA Positioning", ":material/swap_vert:"),
    ]),
    ("Agents", [
        NavPage("views/60_Agents.py",            "All agents",          ":material/smart_toy:"),
        NavPage("views/69_Book.py",              "The Book",            ":material/library_books:"),
        NavPage("views/61_Agent_Singh.py",       "Macro M-Singh",       ":material/article:"),
        NavPage("views/62_Agent_Librarian.py",   "Macro M-Librarian",   ":material/local_library:"),
        NavPage("views/63_Agent_Watcher.py",     "Macro M-Watcher",     ":material/visibility:"),
        NavPage("views/64_Agent_Shield.py",      "Macro M-Shield",      ":material/shield:"),
        NavPage("views/65_Agent_Auctioneer.py",  "Macro M-Auctioneer",  ":material/grading:"),
        NavPage("views/66_Agent_Pulse.py",       "Macro M-Pulse",       ":material/monitor_heart:"),
        NavPage("views/67_Agent_Week_Ahead.py",  "Macro M-Weekly",      ":material/date_range:"),
        NavPage("views/68_Agent_Post_mortem.py", "Macro M-Post-mortem", ":material/query_stats:"),
    ]),
    ("Help", [
        NavPage("views/45_Pricing.py",         "Pricing",         ":material/sell:"),
        NavPage("views/48_Methodology.py",     "Methodology",     ":material/functions:"),
        NavPage("views/11_Data_Sources.py",    "Data Sources",    ":material/database:"),
        NavPage("views/13_Glossary.py",        "Glossary",        ":material/book:"),
        NavPage("views/14_User_Guide.py",      "User Guide",      ":material/help:"),
        NavPage("views/12_Feature_Request.py", "Feature Request", ":material/lightbulb:"),
    ]),
    ("Publishing", [
        NavPage("views/76_Pipeline.py",        "Pipeline",        ":material/event_note:",    ADMIN),
        NavPage("views/10_Alerts.py",          "Alerts",          ":material/notifications:", ADMIN),
        NavPage("views/21_AI_Post_Drafter.py", "AI Post Drafter", ":material/edit_note:",     ADMIN),
        NavPage("views/26_Social_Cards.py",    "Social Cards",    ":material/image:",         ADMIN),
    ]),
    ("Admin", [
        NavPage("views/15_Admin.py",              "Admin",              ":material/admin_panel_settings:", ADMIN),
        NavPage("views/54_Users.py",              "Users",              ":material/group:",                ADMIN),
        NavPage("views/51_Beta_Admin.py",         "Beta Admin",         ":material/how_to_reg:",           ADMIN),
        NavPage("views/53_Subscription_Admin.py", "Subscription Admin", ":material/credit_card:",          ADMIN),
        NavPage("views/22_Subscriber_Growth.py",  "Subscriber Growth",  ":material/group_add:",            ADMIN),
        NavPage("views/40_Subscriber_Sync.py",    "Subscriber Sync",    ":material/sync:",                 ADMIN),
        NavPage("views/23_Reader_Polls.py",       "Reader Polls",       ":material/poll:",                 ADMIN),
        NavPage("views/30_AB_Tests.py",           "A/B Tests",          ":material/compare_arrows:",       ADMIN),
        NavPage("views/31_CTA_Audit.py",          "CTA Audit",          ":material/link:",                 ADMIN),
        NavPage("views/56_Tracker.py",            "Tracker",            ":material/ads_click:",            ADMIN),
    ]),
    # Not listed in the sidebar — the sign-in screen links to them.
    ("Public", [BETA_SIGNUP, SUBSCRIBE]),
]

ALL_PAGES: list[NavPage] = [p for _, pages in SECTIONS for p in pages]
BY_URL: dict[str, NavPage] = {p.url_path: p for p in ALL_PAGES}


def can_see(page: NavPage, admin: bool) -> bool:
    """Whether a signed-in user should see `page` listed in the sidebar."""
    if page.show == HIDDEN:
        return False
    if page.show == ADMIN:
        return admin
    return True


def _keep_auth_in_url() -> None:
    """Mirror the session's auth token into ?auth= so a browser refresh
    doesn't sign the user out. Sidebar navigation drops query params."""
    from dashboard.state import auth_query_string
    qs = auth_query_string()
    token = qs.split("=", 1)[1] if "=" in qs else ""
    if token and st.query_params.get("auth") != token:
        st.query_params["auth"] = token


def build_navigation():
    """Register every page and return the one to run. Call once per run."""
    from dashboard.state import ensure_session_auth, is_admin

    authed = ensure_session_auth()
    admin = authed and is_admin()
    page_locked = bool(st.session_state.get("page_lock"))
    show_sidebar = authed and not page_locked

    nav: dict[str, list] = {}
    for header, pages in SECTIONS:
        built = []
        for p in pages:
            visible = show_sidebar and can_see(p, admin)
            built.append(st.Page(
                p.file,
                title=starred(p.title),   # ★ on the Professional plan's pages
                icon=p.icon,
                url_path=None if p is HOME else p.url_path,
                default=p is HOME,
                visibility="visible" if visible else "hidden",
            ))
        nav[header] = built

    if show_sidebar:
        st.logo(
            str(ASSETS / "mm_wordmark_dark.png"),
            size="large",
            link=None,
            icon_image=str(ASSETS / "mm_mark_dark.png"),
        )
        if not st.session_state.get("desk_session"):  # the desk signs itself in
            _keep_auth_in_url()

    pg = st.navigation(nav, position="sidebar" if show_sidebar else "hidden", expanded=True)

    # Tell password_gate which page is running (it locks single-page users).
    current = BY_URL.get(pg.url_path) or (HOME if pg.url_path == "" else None)
    st.session_state["_nav_slug"] = current.slug if current else ""
    return pg
