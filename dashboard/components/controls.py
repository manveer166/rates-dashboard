"""Shared sidebar controls — date pickers, refresh button, settings."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime, timedelta

import streamlit as st

from dashboard.state import init_session_state, refresh_data, cache_age_str, password_gate, is_admin


def render_sidebar_controls(public: bool = False) -> None:
    """Render the global sidebar controls and update session state.

    Set public=True for pages that should NOT trigger the password gate
    (Methodology). Signed-in users get the full controls there too;
    anonymous visitors only see a Sign in link.
    """
    if not public:
        password_gate()
    init_session_state()

    # Signed-out visitors on a public page just get a way to sign in.
    if not st.session_state.get("site_authenticated"):
        st.sidebar.page_link("views/00_Home.py", label="Sign in", icon=":material/login:")
        return

    # ── Page search (the nav list sits above it) ────────────────────────
    from dashboard.components.search import render_search_box
    render_search_box()

    # ── Date range ──────────────────────────────────────────────────────
    st.sidebar.markdown("<div class='mm-side-label'>Date range</div>",
                        unsafe_allow_html=True)

    preset = st.sidebar.selectbox(
        "Quick select",
        ["Custom", "3 Months", "6 Months", "9 Months", "1 Year", "2 Years", "5 Years"],
        index=4,   # default = 1 Year
    )

    today = datetime.today().date()
    if preset != "Custom":
        days_map = {
            "3 Months": 92,
            "6 Months": 183,
            "9 Months": 274,
            "1 Year":   365,
            "2 Years":  730,
            "5 Years":  1825,
        }
        default_start = today - timedelta(days=days_map[preset])
        default_end   = today
        st.session_state.start_date = str(default_start)
        st.session_state.end_date   = str(default_end)

    col1, col2 = st.sidebar.columns(2)
    with col1:
        start = st.date_input(
            "Start",
            value=datetime.strptime(st.session_state.start_date, "%Y-%m-%d").date(),
            max_value=today,
        )
    with col2:
        end = st.date_input(
            "End",
            value=datetime.strptime(st.session_state.end_date, "%Y-%m-%d").date(),
            max_value=today,
        )

    if start > end:
        st.sidebar.error("Start date must be before end date.")
    else:
        st.session_state.start_date = str(start)
        st.session_state.end_date   = str(end)

    # ── Data & cache ─────────────────────────────────────────────────────
    with st.sidebar.expander("Data", icon=":material/database:"):
        st.session_state.use_cache = st.checkbox(
            "Use disk cache", value=True,
            help="Uncheck to force fresh data fetch from all sources.",
        )
        if st.button(
            "Refresh data",
            icon=":material/refresh:",
            type="primary",
            use_container_width=True,
            disabled=not is_admin(),
            help=None if is_admin() else "Admin only — log in with the admin password to refresh shared data.",
        ):
            refresh_data()
        st.caption(f"Cache: {cache_age_str()}")

    # ── Account ──────────────────────────────────────────────────────────
    st.sidebar.divider()
    import html as _html
    user_label = st.session_state.get("site_user", "") or "Guest"
    role = ("Admin" if is_admin() else
            "Beta" if st.session_state.get("site_user_email") else
            "Subscriber" if st.session_state.get("site_sub_email") else
            "Viewer")
    st.sidebar.markdown(
        f"<div class='mm-side-user'>Signed in as <b>{_html.escape(user_label)}</b>"
        f"<span class='mm-side-role'>{role}</span></div>",
        unsafe_allow_html=True,
    )
    if st.session_state.get("desk_session"):
        # The Mac app's own copy always opens as admin, so there is nothing to log out of.
        st.sidebar.caption("On the Macro Manv desk")
        return
    if st.sidebar.button("Log out", icon=":material/logout:", use_container_width=True):
        # Capture session info BEFORE wiping state — needed for the
        # logout email so we can compute session length + summary.
        from dashboard.state import _send_logout_email

        _user_email   = st.session_state.get("site_user_email", "")
        _user_display = st.session_state.get("site_user", "") or _user_email
        _is_admin     = bool(st.session_state.get("site_admin"))
        _role = (
            "beta"   if _user_email else
            "admin"  if _is_admin   else
            "viewer"
        )
        _started_at = st.session_state.get("session_started_at", "")

        _send_logout_email(
            user_display       = _user_display,
            user_email         = _user_email,
            user_role          = _role,
            session_started_at = _started_at,
            is_admin_session   = _is_admin,
        )

        # Wipe EVERY session_state key — auth markers, page filters,
        # widget state, scratchpads — so the next user logging in on
        # this same browser tab starts genuinely fresh.
        for k in list(st.session_state.keys()):
            st.session_state.pop(k, None)
        try:
            st.query_params.clear()
        except Exception:
            pass
        st.switch_page("views/00_Home.py")
