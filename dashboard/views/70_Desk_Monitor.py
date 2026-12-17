"""Desk Monitor: one screen for the working day.

Top: any feed that has stopped, and your own alerts that are firing. Then a strip of delayed futures with the
yield move they imply. Below, side by side: the standard grid of outrights, curves and flies for each market
(changes, z-scores, percentiles, roll), and a box that prices any structure you type.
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

master = get_master_df()
if master.empty:
    st.title("Desk Monitor")
    st.error("No market data. Refresh the cache from the sidebar.")
    st.stop()
df = S.frame(master, D.swap_curve())
last_close = df["10Y"].dropna().index[-1] if "10Y" in df.columns and df["10Y"].notna().any() else df.index[-1]

st.title("Desk Monitor")
render_data_health(master)
render_fired(df)

# ── Live strip ───────────────────────────────────────────────────────────
# Approximate DV01 per 100 face of each contract's cheapest to deliver, used only to turn a price change into
# a yield change on this strip. The Futures Basis page works the real number out bond by bond.
DV01_100 = {"ZT=F": 0.0169, "ZF=F": 0.0403, "ZN=F": 0.0606, "TN=F": 0.0826, "ZB=F": 0.1267, "UB=F": 0.1626}
SHORT = {"ZT=F": "ZT · 2Y", "ZF=F": "ZF · 5Y", "ZN=F": "ZN · 10Y", "TN=F": "TN · Ultra 10Y", "ZB=F": "ZB · 30Y", "UB=F": "UB · Ultra 30Y"}
live = D.live()
if live.empty:
    st.caption("Delayed futures are not loading from Yahoo at the moment. Closing levels below are unaffected.")
else:
    fut = live[live["symbol"].isin(UST_FUTURES)]
    idx = live[live["symbol"].isin(YIELD_INDICES)]

    def _tick(label: str, last: float, bp) -> str:
        if bp is None or not np.isfinite(bp):
            return f"<div class='t'><span class='l'>{label}</span><span class='v'>{last:.3f}</span></div>"
        cls = "mm-flat" if abs(bp) < 0.05 else ("mm-up" if bp > 0 else "mm-dn")
        return f"<div class='t'><span class='l'>{label}</span><span class='v'>{last:.3f}</span><span class='d {cls}'>{bp:+.1f}bp</span></div>"

    ticks = [_tick(SHORT[r["symbol"]], r["last"], -(r["last"] - r["prev_close"]) / DV01_100[r["symbol"]] if r["prev_close"] else None)
             for _, r in fut.iterrows()]
    ticks += [_tick(f"{YIELD_INDICES[r['symbol']]} yield", r["last"], (r["last"] - r["prev_close"]) * 100 if r["prev_close"] else None)
              for _, r in idx.iterrows()]
    st.markdown(f"<div class='mm-ticker'>{''.join(ticks)}</div>", unsafe_allow_html=True)
    t = pd.Timestamp(fut["time"].max())
    t = t.tz_convert("Europe/London") if t.tzinfo else t
    st.caption(f"Treasury futures delayed about ten minutes, last print {t:%H:%M} London; the bp figure is the yield move the price change "
               "implies (price change over the contract's DV01) since the session opened. Yield tiles are Cboe indices at their last session's close. "
               f"Below: Treasury closes of {last_close:%a %d %b}, other markets a day behind, swaps at traded levels.")

left, right = st.columns([7, 5], gap="medium")

# ── The grid ─────────────────────────────────────────────────────────────
with left:
    st.subheader("The grid")

    def _show(g: pd.DataFrame):
        if g.empty:
            st.info("No data for this market yet. It fills on the next data refresh.")
            return
        g = g.copy()
        g["Level"] = [f"{v:.3f}" if u == "%" else f"{v:+.1f}" for v, u in zip(g["Level"], g["Unit"])]
        as_of = g["As of"].mode().iat[0] if len(g) else ""
        g = g.drop(columns=["Unit", "Kind", "As of"]).rename(columns={"1d (bp)": "1d", "1w (bp)": "1w", "1m (bp)": "1m", "Vol (bp/day)": "Vol", "3m roll (bp)": "Roll 3m", "1y %ile": "%ile 1y"})

        def shade(v):
            if pd.isna(v) or abs(v) < 1.5:
                return ""
            return "background-color: rgba(74,222,128,0.22)" if v > 0 else "background-color: rgba(248,113,113,0.24)"

        def tone(v):
            if pd.isna(v) or abs(v) < 0.05:
                return "color: #6a7e9e"
            return "color: #f87171" if v > 0 else "color: #4ade80"

        sty = (g.style.format({c: "{:+.1f}" for c in ["1d", "1w", "1m", "Roll 3m"]} | {"z 3m": "{:+.2f}", "z 1y": "{:+.2f}", "%ile 1y": "{:.0f}", "Vol": "{:.1f}"}, na_rep="")
               .map(shade, subset=["z 3m", "z 1y"]).map(tone, subset=["1d", "1w", "1m"]))
        st.dataframe(sty, hide_index=True, width="stretch", row_height=28, height=28 * (len(g) + 1) + 4)
        st.caption(f"As of {as_of}.")

    tabs = st.tabs([S.MARKETS[m][0] for m in S.STANDARD] + ["Spreads"])
    for tab, market in zip(tabs, S.STANDARD):
        with tab:
            _show(S.grid(df, market))
    with tabs[-1]:
        _show(S.grid(df, None, S.SPREADS))
    st.caption("Outrights in %, the rest in bp. Curves are long end less short end; flies are twice the belly less the wings; a swap spread is "
               "the swap rate less the government yield. Changes in red are yields or spreads higher, green lower. A shaded z-score is beyond 1.5 "
               "standard deviations. A swap tenor that did not trade three times that day carries its last level for up to five days.")

# ── Structure box ────────────────────────────────────────────────────────
with right:
    st.subheader("Price a structure")
    text = st.text_input("Structure", value="2s10s", key="dm_struct_in", label_visibility="collapsed",
                         placeholder="2s10s · uk 2s5s10s · sofr 5y · 10y swap spread · us 10y vs de 10y")
    st.caption("`2s5s10s` `uk 5s30s` `sofr 5y` `10y swap spread` `us 10y vs de 10y` `sonia 2s10s` `eu 2s3s` `us 2s10s vs uk 2s10s`")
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
            roll = S.roll_3m(df, s)
            st.markdown(f"**{s.label}** · as of {stt['as_of']:%a %d %b}")

            def _chg(v: float) -> str:
                cls = "mm-flat" if not np.isfinite(v) or abs(v) < 0.05 else ("mm-up" if v > 0 else "mm-dn")
                return f"<span class='{cls}'>{v:+.1f}</span>"

            figures = [("Level", fmt(stt["level"])), ("1 day, bp", _chg(stt["d1"])), ("1 week, bp", _chg(stt["w1"])), ("1 month, bp", _chg(stt["m1"])),
                       ("z, 3m", f"{stt['z3m']:+.2f}"), ("z, 1y", f"{stt['z1y']:+.2f}"), ("%ile, 1y", f"{stt['pct1y']:.0f}"),
                       ("Vol, bp/day", f"{stt['vol']:.1f}"), ("Roll 3m, bp", "n/a" if not np.isfinite(roll) else f"{roll:+.1f}")]
            st.markdown("<div class='mm-kv'>" + "".join(f"<div class='k'><div class='l'>{k}</div><div class='v'>{v}</div></div>" for k, v in figures)
                        + "</div>", unsafe_allow_html=True)
            h = x.tail(504)
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=h.index, y=h.values, mode="lines", name=s.label, line=dict(color="#4fc3f7", width=1.6)))
            mu, sd = x.tail(252).mean(), x.tail(252).std()
            for lvl, nm, dash in ((mu, "mean", "dash"), (mu + 2 * sd, "+2σ", "dot"), (mu - 2 * sd, "−2σ", "dot")):
                fig.add_hline(y=lvl, line_dash=dash, line_color="#6a7e9e", line_width=1, annotation_text=nm, annotation_position="right",
                              annotation_font_size=10)
            fig.update_layout(template=PLOTLY_THEME, height=280, margin=dict(l=8, r=44, t=8, b=8), yaxis_title=None, showlegend=False)
            st.plotly_chart(fig, width="stretch")
            st.caption(f"One-year range {fmt(stt['lo1y'])} to {fmt(stt['hi1y'])}, mean {fmt(stt['mean1y'])}. Lines are the one-year mean and two standard "
                       "deviations either side. Roll is the change in the level over three months if the curve does not move.")
            if s.kind != "outright":
                w = S.dv01_weights(df, s)
                if w:
                    with st.expander("Weights for $10,000 a basis point"):
                        st.dataframe(pd.DataFrame(w), hide_index=True, width="stretch", row_height=28)
                        st.caption("Risk-weighted on par-bond DV01. Pay or short the legs the level adds and receive or go long the ones it subtracts, to be long the level.")
