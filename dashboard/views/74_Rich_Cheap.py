"""Rich / Cheap: every Treasury note and bond against a fitted curve.

A cubic-spline zero curve is fitted to the Treasury's end-of-day prices for all off-the-run notes and bonds.
Each bond's spread is its yield less the yield the curve gives it: positive is cheap, negative is rich.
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

from data.fetchers import ust
from fixed_income import bonds as B

st.set_page_config(page_title="Rich / Cheap", page_icon="🎯", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Rich / Cheap")

st.title("🎯 Rich / Cheap")
st.caption("Every Treasury note and bond against a fitted curve: which issues are rich, which are cheap, and how the on-the-runs trade.")


@st.cache_data(ttl=3600, show_spinner="Fitting the curve to every note and bond…")
def _load():
    bonds, day = ust.universe()
    if bonds.empty:
        return pd.DataFrame(), {"error": "The Treasury's end-of-day prices could not be loaded."}, None
    rc, info = B.rich_cheap(bonds, day)
    return rc, info, day


rc, info, day = _load()
if rc.empty:
    st.error(info.get("error", "No data.") + " Try again in a few minutes.")
    st.stop()

c = st.columns(4)
c[0].metric("Prices as of", f"{day:%a %d %b}")
c[1].metric("Bonds in the fit", info["bonds"])
c[2].metric("Fit error", f"{info['rms_bp']:.1f}bp", help="Root-mean-square gap between market and fitted yields. Spreads inside this are noise.")
otr = rc[rc["otr"]]
c[3].metric("On-the-run premium", f"{otr['spread_bp'].mean():+.1f}bp", help="Average spread of the seven on-the-run issues. Negative means they trade rich to the curve.")

fig = go.Figure()
off = rc[~rc["otr"]]
fig.add_trace(go.Scatter(x=off["years"], y=off["spread_bp"], mode="markers", name="Off the run",
                         marker=dict(size=7, color=off["coupon"], colorscale="Viridis", showscale=True, colorbar=dict(title="Coupon")),
                         text=[f"{cp:.3f}% {m:%b %Y}<br>{cu}" for cp, m, cu in zip(off["coupon"], off["maturity"], off["cusip"])],
                         hovertemplate="%{text}<br>%{y:+.1f}bp<extra></extra>"))
fig.add_trace(go.Scatter(x=otr["years"], y=otr["spread_bp"], mode="markers+text", name="On the run", marker=dict(size=13, color="#FF6B6B", symbol="diamond"),
                         text=[f"{int(o)}Y" if pd.notna(o) else "" for o in otr["original_years"]], textposition="top center"))
fig.add_hline(y=0, line_color="#8892a0")
fig.update_layout(template=PLOTLY_THEME, height=440, margin=dict(l=10, r=10, t=30, b=10), xaxis_title="Years to maturity",
                  yaxis_title="Yield less fitted yield (bp): cheap above, rich below", legend=dict(orientation="h", y=1.08))
st.plotly_chart(fig, width="stretch")


def _table(d: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame({"CUSIP": d["cusip"], "Coupon": d["coupon"], "Maturity": d["maturity"].dt.strftime("%d %b %Y"), "Years": d["years"],
                        "Price": d["price"], "Yield": d["yield"], "Fitted yield": d["model_yield"], "Spread (bp)": d["spread_bp"],
                        "DV01 per 100": d["dv01"], "On the run": np.where(d["otr"], "yes", "")})
    return out


FMT = {"Coupon": "{:.3f}", "Years": "{:.2f}", "Price": "{:.3f}", "Yield": "{:.3f}", "Fitted yield": "{:.3f}", "Spread (bp)": "{:+.1f}", "DV01 per 100": "{:.4f}"}
a, b = st.columns(2)
with a:
    st.subheader("Cheapest")
    st.dataframe(_table(rc.sort_values("spread_bp", ascending=False).head(12)).style.format(FMT), hide_index=True, width="stretch")
with b:
    st.subheader("Richest")
    st.dataframe(_table(rc.sort_values("spread_bp").head(12)).style.format(FMT), hide_index=True, width="stretch")

st.subheader("On the run")
st.dataframe(_table(otr.sort_values("years")).style.format(FMT), hide_index=True, width="stretch")

st.subheader("Find a bond or a sector")
lo, hi = st.slider("Years to maturity", 0.5, 30.5, (0.5, 30.5), step=0.5)
sector = rc[(rc["years"] >= lo) & (rc["years"] <= hi)].sort_values("years")
st.dataframe(_table(sector).style.format(FMT), hide_index=True, width="stretch", height=420)
st.download_button("Download this table (CSV)", _table(sector).to_csv(index=False), file_name=f"rich_cheap_{day:%Y%m%d}.csv", mime="text/csv")

st.caption(f"Method. Prices are the Treasury's FedInvest end-of-day marks for {day:%d %B %Y}, settled the next business day. Yields are street convention "
           "(semi-annual, actual/actual). The curve is a natural cubic spline of zero rates with knots at 3 and 6 months and 1, 2, 3, 5, 7, 10, 15, 20, 25 "
           "and 30 years, fitted to dirty prices weighted by DV01, leaving out the on-the-run issues. Old high-coupon bonds usually screen as outliers: "
           "they trade on tax and liquidity as much as on the curve. No repo specialness is taken into account, so a bond that looks rich may be earning it in financing.")
