"""Futures Basis: each Treasury futures contract against the bonds that can be delivered into it.

Cheapest to deliver, net basis, implied repo, the contract's forward yield and its DV01, worked out bond by
bond from the Treasury's end-of-day prices and CME's conversion-factor formula.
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

from data.fetchers import market, ust
from fixed_income import basis as X

st.set_page_config(page_title="Futures Basis", page_icon="⚖️", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Futures Basis")

st.title("⚖️ Futures Basis")
st.caption("Cheapest to deliver, net basis and implied repo for every Treasury futures contract, and the DV01 to hedge with.")
master = get_master_df()


@st.cache_data(ttl=3600, show_spinner="Pricing every deliverable bond…")
def _load():
    bonds, day = ust.universe()
    if bonds.empty:
        return bonds, None, pd.DataFrame(), (0, 0)
    y, m = X.front_month(day)
    px = market.closes([X.symbol(r, y, m) for r in X.CONTRACTS], period="1mo")
    if not px.empty:
        px.index = pd.to_datetime(px.index).tz_localize(None).normalize()
    return bonds, day, px, (y, m)


bonds, day, px, (yy, mm) = _load()
if bonds.empty or day is None:
    st.error("The Treasury's end-of-day prices could not be loaded. Try again in a few minutes.")
    st.stop()
if px.empty:
    st.error("Futures prices are not loading from Yahoo, so the basis cannot be computed right now.")
    st.stop()
sofr, _ = D.last(master, "SOFR", 4.0)
repo = st.number_input("Financing rate to delivery (%)", value=float(round(sofr, 2)), step=0.05,
                       help="One flat rate for every bond. It starts at the latest SOFR fixing; put in your own term repo rate if you have one.")

summaries, tables = [], {}
for root in X.CONTRACTS:
    sym = X.symbol(root, yy, mm)
    if sym not in px.columns:
        continue
    f = px[sym].dropna()
    f = f[f.index <= pd.Timestamp(day)]
    if f.empty:
        continue
    tab, summ = X.analyse(root, bonds, float(f.iloc[-1]), day, repo, yy, mm)
    if "error" in summ:
        continue
    summaries.append(summ)
    tables[summ["contract"]] = tab

if not summaries:
    st.error("No contract could be priced: futures closes and bond prices do not overlap yet.")
    st.stop()
st.caption(f"Bond prices: Treasury end-of-day marks for {day:%a %d %b %Y}. Futures: settlement the same day. Delivery month {pd.Timestamp(yy, mm, 1):%B %Y}.")
top = pd.DataFrame([{"Contract": s["contract"], "": s["name"], "Futures": s["futures"], "Cheapest to deliver": s["ctd"],
                     "Implied repo (%)": s["implied_repo"], "Less financing (bp)": (s["implied_repo"] - repo) * 100,
                     "Net basis (32nds)": s["net_basis"], "Forward yield (%)": s["forward_yield"], "DV01 ($ a contract)": s["dv01"],
                     "Switch cushion (bp)": s["switch_cushion_bp"], "Basket": s["basket"], "Last delivery": s["delivery"]} for s in summaries])
st.dataframe(top.style.format({"Futures": "{:.3f}", "Implied repo (%)": "{:.2f}", "Less financing (bp)": "{:+.0f}", "Net basis (32nds)": "{:+.1f}",
                               "Forward yield (%)": "{:.3f}", "DV01 ($ a contract)": "{:.0f}", "Switch cushion (bp)": "{:.0f}"}, na_rep=""),
             hide_index=True, width="stretch")
st.caption("Implied repo is the return from buying the bond and delivering it into the contract. When it sits above your financing rate the "
           "futures are rich to cash; below, cheap. Switch cushion is how far the cheapest bond's implied repo is ahead of the next one: "
           "a small number means the delivery option is live.")

st.subheader("Hedge ratios")
c1, c2, c3 = st.columns(3)
tenor = c1.selectbox("Hedge a position in", ["2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"], index=4)
size = c2.number_input("Size ($mm)", value=100.0, step=10.0)
from fixed_income.risk import dv01_par
y_now, _ = D.last(master, tenor, 4.5)
pos = dv01_par(float(tenor.rstrip("Y")), y_now) * size
c3.metric("Position DV01", f"${pos:,.0f} a bp")
h = pd.DataFrame([{"Contract": s["contract"], "": s["name"], "DV01 ($ a contract)": s["dv01"], "Contracts to hedge": pos / s["dv01"]} for s in summaries])
st.dataframe(h.style.format({"DV01 ($ a contract)": "{:.0f}", "Contracts to hedge": "{:,.0f}"}), hide_index=True, width="stretch")
st.caption("Par-bond DV01 for the position, cheapest-to-deliver DV01 over its conversion factor for each contract. A hedge in a contract "
           "at a different point on the curve leaves you with curve risk between the two.")

st.subheader("The baskets")
pick = st.selectbox("Contract", list(tables), index=min(2, len(tables) - 1))
t = tables[pick].copy()
t["Maturity"] = t["Maturity"].dt.strftime("%d %b %Y")
st.dataframe(t.style.format({"Coupon": "{:.3f}", "Price": "{:.3f}", "Yield": "{:.3f}", "CF": "{:.4f}", "Gross basis (32nds)": "{:+.1f}", "Carry (32nds)": "{:+.1f}",
                             "Net basis (32nds)": "{:+.1f}", "Implied repo (%)": "{:.2f}", "Forward yield": "{:.3f}", "DV01 ($ a contract)": "{:.0f}"}),
             hide_index=True, width="stretch")
st.caption("Limits. Prices are the Treasury's end-of-day marks, not executable quotes. Financing is one flat rate, so net basis and implied repo "
           "are good to a few ticks. The delivery options (quality, timing, end of month) are not valued. Conversion factors follow CME's published formula.")
