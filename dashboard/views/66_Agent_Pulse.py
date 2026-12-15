"""Page 66 — Macro M-Pulse: US and UK data releases on the day."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate

st.set_page_config(page_title="Macro M-Pulse", page_icon="💓", layout="wide")
password_gate()
init_session_state()
render_page_header(current="Macro M-Pulse")

from dashboard.components.agents_hub import render_agent  # noqa: E402

render_agent("pulse")
