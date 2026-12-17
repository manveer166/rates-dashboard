"""Desk Monitor: one screen for the working day.

Top to bottom: any feed that has stopped, your own alerts that are firing, delayed futures with the yield
move they imply, a box that prices any structure you type, and the standard grid of outrights, curves and
flies for each market with changes, z-scores, percentiles and roll.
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
from dashboard.components.user_alerts import render_fired
from dashboard.state import get_master_df, init_session_state, password_gate
from data.fetchers.market import UST_FUTURES, YIELD_INDICES
from fixed_income import structures as S

st.set_page_config(page_title="Desk Monitor", page_icon="🖥️", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Desk Monitor")

st.title("🖥️ Desk Monitor")
master = get_master_df()
if master.empty:
    st.error("No market data. Refresh the cache from the sidebar.")
    st.stop()
df = S.frame(master, D.swap_curve())
render_data_health(master)
render_fired(df)

# ── Live strip ───────────────────────────────────────────────────────────
# Approximate DV01 per 100 face of each contract's cheapest to deliver, used only to turn a price change into
# a yield change on this strip. The Futures Basis page works the real number out bond by bond.
DV01_100 = {"ZT=F": 0.0169, "ZF=F": 0.0403, "ZN=F": 0.0606, "TN=F": 0.0826, "ZB=F": 0.1267, "UB=F": 0.1626}
live = D.live()
st.subheader("Now")
if live.empty:
    st.caption("Delayed futures are not loading from Yahoo at the moment. Closing levels below are unaffected.")
else:
    fut = live[live["symbol"].isin(UST_FUTURES)]
    cols = st.columns(max(len(fut), 1))
    for col, (_, r) in zip(cols, fut.iterrows()):
        name, _ = UST_FUTURES[r["symbol"]]
        if r["prev_close"]:
            dp = r["last"] - r["prev_close"]
            col.metric(f"{name} future", f"{r['last']:.3f}", f"{-dp / DV01_100[r['symbol']]:+.1f}bp in yield", delta_color="inverse")
        else:
            col.metric(f"{name} future", f"{r['last']:.3f}")
    t = fut["time"].max()
    idx = live[live["symbol"].isin(YIELD_INDICES)]
    bits = [f"{YIELD_INDICES[r['symbol']]} {r['last']:.3f}% ({(r['last'] - r['prev_close']) * 100:+.1f}bp)" for _, r in idx.iterrows() if r["prev_close"]]
    st.caption(f"Front Treasury futures, delayed about ten minutes, last print {pd.Timestamp(t).tz_convert('Europe/London'):%H:%M} London. "
               f"The yield move is the price change over the contract's DV01, against the last settlement. "
               + ("Cboe yield indices at their last session: " + " · ".join(bits) + "." if bits else ""))

# ── Structure box ────────────────────────────────────────────────────────
st.subheader("Price a structure")
c1, c2 = st.columns([3, 2])
text = c1.text_input("Type a structure", value=st.session_state.get("dm_struct", "2s10s"), key="dm_struct_in",
                     help="An outright, curve, fly or spread in any market the dashboard has.")
c2.caption("Try: `2s5s10s` · `uk 5s30s` · `sofr 5y` · `10y swap spread` · `us 10y vs de 10y` · `sonia 2s10s` · "
           "`eu 2s3s` · `uk 30y swap spread` · `us 2s10s vs uk 2s10s`")
s = S.parse(text)
if s is None:
    st.warning("I can't read that. Use tenors like 2y or 2s10s, with a market in front if it isn't Treasuries: us, sofr, uk, sonia, de, eu, estr, euribor, jp.")
else:
    x = S.series(df, s)
    stt = S.stats(x, s.unit)
    if not stt:
        st.warning(f"No history for {s.label}: one of its legs has no data. Columns needed: {', '.join(s.columns)}.")
    else:
        fmt = (lambda v: f"{v:.3f}%") if s.unit == "%" else (lambda v: f"{v:+.1f}bp")
        m = st.columns(7)
        m[0].metric(s.label, fmt(stt["level"]), f"{stt['d1']:+.1f}bp today", delta_color="off")
        m[1].metric("1 week", f"{stt['w1']:+.1f}bp")
        m[2].metric("1 month", f"{stt['m1']:+.1f}bp")
        m[3].metric("z-score, 3m", f"{stt['z3m']:+.2f}")
        m[4].metric("z-score, 1y", f"{stt['z1y']:+.2f}")
        m[5].metric("1y percentile", f"{stt['pct1y']:.0f}")
        roll = S.roll_3m(df, s)
        m[6].metric("3m roll", "n/a" if not np.isfinite(roll) else f"{roll:+.1f}bp", help="Change in the level over three months if the curve does not move.")
        h = x.tail(504)
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=h.index, y=h.values, mode="lines", name=s.label, line=dict(color="#00D4FF", width=2)))
        mu, sd = x.tail(252).mean(), x.tail(252).std()
        for lvl, nm, dash in ((mu, "1y mean", "dash"), (mu + 2 * sd, "+2σ", "dot"), (mu - 2 * sd, "−2σ", "dot")):
            fig.add_hline(y=lvl, line_dash=dash, line_color="#8892a0", annotation_text=nm, annotation_position="right")
        fig.update_layout(template=PLOTLY_THEME, height=320, margin=dict(l=10, r=60, t=20, b=10), yaxis_title=s.unit, showlegend=False)
        st.plotly_chart(fig, width="stretch")
        st.caption(f"As of {stt['as_of']:%a %d %b}. One-year range {fmt(stt['lo1y'])} to {fmt(stt['hi1y'])}, mean {fmt(stt['mean1y'])}. "
                   f"Daily vol {stt['vol']:.1f}bp over 20 days.")
        if s.kind != "outright":
            w = S.dv01_weights(df, s)
            if w:
                with st.expander("Weights for $10,000 a basis point"):
                    st.dataframe(pd.DataFrame(w), hide_index=True, width="stretch")
                    st.caption("Risk-weighted on par-bond DV01. Pay/short the legs the level adds, receive/long the ones it subtracts, to be long the level.")

# ── The grid ─────────────────────────────────────────────────────────────
st.subheader("The grid")


def _show(g: pd.DataFrame):
    if g.empty:
        st.info("No data for this market yet. It fills on the next data refresh.")
        return
    g = g.copy()
    g["Level"] = [f"{v:.3f}%" if u == "%" else f"{v:+.1f}" for v, u in zip(g["Level"], g["Unit"])]
    g = g.drop(columns=["Unit", "Kind"])
    num = ["1d (bp)", "1w (bp)", "1m (bp)", "z 3m", "z 1y", "1y %ile", "Vol (bp/day)", "3m roll (bp)"]

    def shade(v):
        if pd.isna(v) or abs(v) < 1.5:
            return ""
        return "background-color: rgba(107,203,119,0.35)" if v > 0 else "background-color: rgba(255,107,107,0.35)"

    sty = (g.style.format({c: "{:+.1f}" for c in ["1d (bp)", "1w (bp)", "1m (bp)", "3m roll (bp)"]} | {"z 3m": "{:+.2f}", "z 1y": "{:+.2f}", "1y %ile": "{:.0f}", "Vol (bp/day)": "{:.1f}"}, na_rep="")
           .map(shade, subset=["z 3m", "z 1y"]))
    st.dataframe(sty, hide_index=True, width="stretch", height=min(38 * (len(g) + 1) + 4, 520))


tabs = st.tabs([S.MARKETS[m][0] for m in S.STANDARD] + ["Spreads"])
for tab, market in zip(tabs, S.STANDARD):
    with tab:
        _show(S.grid(df, market))
with tabs[-1]:
    _show(S.grid(df, None, S.SPREADS))
st.caption("Outrights in %, everything else in bp. Curves are long end less short end; flies are twice the belly less the wings; "
           "a swap spread is the swap rate less the government yield. A shaded z-score is beyond 1.5 standard deviations. "
           "Government curves are official closes, a day behind outside the US. Swap curves are traded levels from DTCC's "
           "public repository: a tenor that did not trade three times that day carries its last level for up to five days.")
