"""Swaps: traded swap curves against the government curves, and the swap spreads between them.

The swap levels are executed trades from DTCC's public swap repository, closed each day as the median of the
trades in the last three hours of the local session. Nothing here is a dealer quote.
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

from fixed_income import structures as S

st.set_page_config(page_title="Swaps", page_icon="🔁", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Swaps")

st.title("🔁 Swaps and Swap Spreads")
st.caption("Traded SOFR, SONIA, €STR and Euribor swap curves, set against Treasuries, gilts and Bunds.")
master = get_master_df()
swaps = D.swap_curve()
render_data_health(master)
if swaps.empty:
    st.error("The swap store is empty and DTCC could not be reached. It fills on the next data refresh.")
    st.stop()
df = S.frame(master, swaps)
counts = D.swap_counts()

PAIRS = {
    "🇺🇸 USD": ("SOFR", "UST", "SOFR swap", "Treasury"),
    "🇬🇧 GBP": ("SONIA", "GILT", "SONIA swap", "Gilt"),
    "🇪🇺 EUR": ("ESTR", "BUND", "€STR swap", "Bund"),
}
tabs = st.tabs(list(PAIRS) + ["Trades behind the curve"])
for tab, (sw, gv, sw_name, gv_name) in zip(tabs, PAIRS.values()):
    with tab:
        sw_pat, sw_ten = S.MARKETS[sw][1], [t for t in S.TENOR_YEARS if S.MARKETS[sw][1].format(t) in df.columns and S.TENOR_YEARS[t] >= 1]
        gv_pat, gv_ten = S.MARKETS[gv][1], S.MARKETS[gv][2]
        rows = []
        for t in sw_ten:
            x = df[sw_pat.format(t)].dropna()
            if x.empty:
                continue
            row = {"Tenor": t, sw_name: x.iloc[-1], "1d (bp)": (x.iloc[-1] - x.iloc[-2]) * 100 if len(x) > 1 else np.nan,
                   "1w (bp)": (x.iloc[-1] - x.iloc[-6]) * 100 if len(x) > 5 else np.nan, "As of": x.index[-1].strftime("%d %b")}
            g = gv_pat.format(t)
            if t in gv_ten and g in df.columns and df[g].dropna().size:
                sp = ((df[sw_pat.format(t)] - df[g]) * 100).dropna()
                row[gv_name] = df[g].dropna().iloc[-1]
                if len(sp) > 20:
                    w = sp.tail(252)
                    row["Swap spread (bp)"] = sp.iloc[-1]
                    row["Spread 1w (bp)"] = sp.iloc[-1] - sp.iloc[-6] if len(sp) > 5 else np.nan
                    row["Spread z 1y"] = (sp.iloc[-1] - w.mean()) / w.std() if w.std() > 0 else np.nan
            rows.append(row)
        tbl = pd.DataFrame(rows)
        if tbl.empty:
            st.info("No traded levels for this curve yet.")
            continue
        a, b = st.columns([3, 2])
        with a:
            fig = go.Figure()
            yrs = [S.TENOR_YEARS[t] for t in tbl["Tenor"]]
            fig.add_trace(go.Scatter(x=yrs, y=tbl[sw_name], mode="lines+markers", name=sw_name, line=dict(color="#00D4FF", width=2.5)))
            if gv_name in tbl:
                gg = tbl.dropna(subset=[gv_name])
                fig.add_trace(go.Scatter(x=[S.TENOR_YEARS[t] for t in gg["Tenor"]], y=gg[gv_name], mode="lines+markers", name=gv_name, line=dict(color="#FFD93D", width=2.5)))
            month_ago = df[[sw_pat.format(t) for t in tbl["Tenor"]]].ffill().iloc[-22] if len(df) > 22 else None
            if month_ago is not None:
                fig.add_trace(go.Scatter(x=yrs, y=month_ago.values, mode="lines", name=f"{sw_name}, a month ago", line=dict(color="#8892a0", dash="dot")))
            fig.update_layout(template=PLOTLY_THEME, height=380, margin=dict(l=10, r=10, t=30, b=10), xaxis_title="Years", yaxis_title="%", legend=dict(orientation="h", y=1.1))
            st.plotly_chart(fig, width="stretch")
        with b:
            fmt = {sw_name: "{:.3f}", gv_name: "{:.3f}", "1d (bp)": "{:+.1f}", "1w (bp)": "{:+.1f}", "Swap spread (bp)": "{:+.1f}", "Spread 1w (bp)": "{:+.1f}", "Spread z 1y": "{:+.2f}"}
            st.dataframe(tbl.style.format({k: v for k, v in fmt.items() if k in tbl}, na_rep=""), hide_index=True, width="stretch", height=420)
        fig = go.Figure()
        for t, color in zip(["2Y", "5Y", "10Y", "30Y"], ["#fb923c", "#fbbf24", "#4fc3f7", "#a78bfa"]):
            if sw_pat.format(t) in df.columns and gv_pat.format(t) in df.columns:
                sp = ((df[sw_pat.format(t)] - df[gv_pat.format(t)]) * 100).dropna()
                if len(sp):
                    fig.add_trace(go.Scatter(x=sp.index, y=sp.values, mode="lines", name=f"{t}", line=dict(color=color)))
        if fig.data:
            fig.update_layout(template=PLOTLY_THEME, height=320, title=f"{sw_name} less {gv_name.lower()} yield, bp", margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h", y=1.15))
            st.plotly_chart(fig, width="stretch")
        note = {"UST": "Treasury par yields from Treasury.gov.", "GILT": "Gilt yields are the Bank of England's fitted zero-coupon curve, so the spread is against a fitted yield, not a specific gilt.",
                "BUND": "Bund yields are the Bundesbank's fitted curve for Federal securities. The classic Bund swap spread uses Euribor swaps; type `de 10y swap spread` in the Desk Monitor for that."}[gv]
        st.caption(f"Swap spread = swap rate less government yield, each in its own quoting convention. A negative number means the government bond yields more than the swap. {note}")

with tabs[-1]:
    st.markdown("How many trades stand behind each closing level. A tenor needs three trades in a day to print; below that the curve carries the last level.")
    if counts.empty:
        st.info("No counts stored yet.")
    else:
        last = counts.tail(5).T
        last.columns = [c.strftime("%a %d %b") for c in last.columns]
        avg = counts.tail(60).mean().round(0).rename("60-day average")
        st.dataframe(last.join(avg).dropna(how="all").astype("Int64", errors="ignore"), width="stretch", height=560)
    st.caption("Source: DTCC Data Repository public price dissemination (CFTC rates). New, outright, spot-starting fixed-float swaps with no upfront payment; packages such as curves, flies and swap-spread trades are left out because their legs are reported off-market.")
