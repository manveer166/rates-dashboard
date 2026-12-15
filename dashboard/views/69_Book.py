"""Page 69 — the book: every open idea, where to take it, the stop, the target and why it is on."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st

from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate

st.set_page_config(page_title="The Book", page_icon="📒", layout="wide")
password_gate()
init_session_state()
render_page_header(current="The Book")

from dashboard.components.agents_hub import render_book  # noqa: E402

render_book()
