"""Page 64 — Macro M-Shield: risk on a book you upload."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate

st.set_page_config(page_title="Macro M-Shield", page_icon="🛡️", layout="wide")
password_gate()
init_session_state()
render_page_header(current="Macro M-Shield")

from dashboard.components.agents_hub import render_agent  # noqa: E402

render_agent("shield")
