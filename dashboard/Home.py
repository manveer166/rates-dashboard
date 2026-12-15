"""
Entry point for the Rates Dashboard.
Run with: streamlit run dashboard/Home.py

This file only routes. The Home page itself is views/00_Home.py; the page
list, sidebar sections and who sees what live in dashboard/nav.py.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st

from dashboard.nav import build_navigation

st.set_page_config(
    page_title="Macro Manv · Rates Dashboard",
    page_icon=str(Path(__file__).parent.parent / "assets" / "mm_mark_dark.png"),
    layout="wide",
    initial_sidebar_state="expanded",
)

build_navigation().run()
