"""Page 67 — Macro M-Weekly: Sunday's week ahead and Friday's week in review."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate

st.set_page_config(page_title="Macro M-Weekly", page_icon="🗓️", layout="wide")
password_gate()
init_session_state()
render_page_header(current="Macro M-Weekly")

from dashboard.components.agents_hub import render_agent  # noqa: E402

render_agent("weekahead")
