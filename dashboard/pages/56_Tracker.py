"""Page 56 — Tracker (admin only).

Where signed-in testers click and where the mouse goes on the dashboard: a click map and a mouse map for each
page, what gets clicked most, a table per tester and one tester's trail. The recording is done by
dashboard/components/tracker.py, which the page header runs on every page; this page only reads it back.
"""

from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.controls import render_sidebar_controls
from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate, is_admin

st.set_page_config(page_title="Tracker", page_icon="🖱️", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Tracker")

if not is_admin():
    st.error("Admin login required to view this page.")
    st.stop()

from dashboard.components import tracker_view  # noqa: E402

tracker_view.render()
