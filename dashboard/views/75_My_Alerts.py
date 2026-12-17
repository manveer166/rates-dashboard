"""My Alerts: set your own levels and see them fire inside the dashboard.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import PLOTLY_THEME
from dashboard import desk_data as D
from dashboard.components.controls import render_sidebar_controls
from dashboard.components.data_health import render_data_health
from dashboard.components.header import render_page_header
from dashboard.state import get_master_df, init_session_state, password_gate

from dashboard.components import user_alerts as A
from fixed_income import structures as S

st.set_page_config(page_title="My Alerts", page_icon="🔔", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="My Alerts")

st.title("🔔 My Alerts")
st.caption("Your own levels on any structure. A firing alert shows at the top of the Desk Monitor and the Home page whenever you open them.")
master = get_master_df()
df = S.frame(master, D.swap_curve())
A.render_fired(df)

st.subheader("Add an alert")
c1, c2, c3 = st.columns([3, 2, 1])
text = c1.text_input("Structure", value="2s10s", help="Typed the same way as in the Desk Monitor: 2s10s, uk 5y, 10y swap spread, us 10y vs de 10y.")
cond = c2.selectbox("Fires when", list(A.CONDITIONS), format_func=A.CONDITIONS.get)
s = S.parse(text)
stt = S.stats(S.series(df, s), s.unit) if s is not None else {}
default = 0.0
if stt:
    default = {"above": stt["level"], "below": stt["level"], "z_above": 2.0, "z_below": -2.0, "move": 10.0}[cond]
value = c3.number_input("Value", value=float(round(default, 2)), step=0.05 if (s is not None and s.unit == "%" and cond in ("above", "below")) else 1.0)
note = st.text_input("Note to yourself (optional)", placeholder="Why this level matters")
if s is None:
    st.warning("I can't read that structure.")
elif not stt:
    st.warning(f"No data for {s.label} yet, so an alert on it could not fire.")
else:
    lvl = f"{stt['level']:.3f}%" if s.unit == "%" else f"{stt['level']:+.1f}bp"
    st.caption(f"{s.label} is {lvl} as of {stt['as_of']:%d %b}, z-score {stt['z1y']:+.2f} on a year, {stt['d1']:+.1f}bp on the day.")
    if st.button("Add alert", type="primary"):
        A.add(text, cond, value, note)
        st.rerun()

st.subheader("Your alerts")
rows = A.evaluate(df)
if not rows:
    st.info("None yet.")
for a in rows:
    c1, c2, c3 = st.columns([5, 3, 1])
    c1.markdown(("🔴 " if a["firing"] else "⚪ ") + f"**{A.describe(a)}**" + (f"  \n{a['note']}" if a.get("note") else ""))
    if a.get("reading") is None:
        c2.caption(a.get("why", ""))
    else:
        lvl = f"{a['level']:.3f}%" if a.get("unit") == "%" else f"{a['level']:+.1f}bp"
        c2.caption(f"Now {lvl} · {a['d1']:+.1f}bp today · z {a['z1y']:+.2f} · {a['as_of']}")
    if c3.button("Remove", key=f"rm_{a['id']}"):
        A.remove(a["id"])
        st.rerun()
st.caption(f"Signed in as {A.user_key()}. Alerts are checked against closing data each time you open the dashboard; they are not pushed to your phone or email.")
