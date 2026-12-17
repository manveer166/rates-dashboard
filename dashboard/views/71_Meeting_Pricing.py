"""Meeting Pricing: what the market prices for every Fed, Bank of England and ECB decision.

The BoE and ECB paths are read from meeting-dated OIS that actually traded (DTCC's public swap repository),
the Fed path from fed funds futures. Where no meeting-dated swap traded, the BoE path falls back to the
Bank's own fitted SONIA curve and says so on the row.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
warnings.filterwarnings("ignore")

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import PLOTLY_THEME
from dashboard import desk_data as D
from dashboard.components.controls import render_sidebar_controls
from dashboard.components.data_health import render_data_health
from dashboard.components.header import render_page_header
from dashboard.state import get_master_df, init_session_state, password_gate
from fixed_income import meetings as M

st.set_page_config(page_title="Meeting Pricing", page_icon="🏛️", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Meeting Pricing")

st.title("Meeting Pricing")
st.caption("The overnight rate the market prices after each central bank decision, and how much of a 25bp move "
           "that is. Bank of England and ECB from meeting-dated swaps that traded; Fed from fed funds futures.")

master = get_master_df()
render_data_health(master)
today = D.today()
meet = D.meeting_trades()
COLORS = {"now": "#00D4FF", "week": "#8892a0"}


def _overnight(col: str, fallback_col: str | None = None):
    v, when = D.last(master, col)
    if v is None and fallback_col:
        v, when = D.last(master, fallback_col)
    return v, when


def _chart(now: pd.DataFrame, week: pd.DataFrame, start: float, title: str) -> go.Figure:
    fig = go.Figure()
    for df, name, color, dash in ((week, "A week ago", COLORS["week"], "dot"), (now, "Latest", COLORS["now"], "solid")):
        if df is None or df.empty:
            continue
        x = [pd.Timestamp(today)] + list(df["Meeting"])
        y = [start] + list(df["Rate after"])
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines+markers", name=name, line=dict(color=color, dash=dash, shape="hv", width=2.5)))
    fig.update_layout(template=PLOTLY_THEME, title=title, height=340, margin=dict(l=8, r=8, t=40, b=8),
                      yaxis_title=None, yaxis_ticksuffix="%", legend=dict(orientation="h", y=1.14, x=1, xanchor="right"))
    return fig


def _show(bank: str, now: pd.DataFrame, week: pd.DataFrame, start: float, start_when, name: str, policy_note: str, method: str):
    if now is None or now.empty:
        st.warning(f"No {bank} pricing could be built today. {method}")
        return
    st.markdown(f"**{M.headline(now, name)}**")
    a = now.iloc[0]
    c = st.columns(4)
    days = (a["Meeting"].date() - today).days
    c[0].metric("Next decision", f"{a['Meeting']:%a %d %b}", "today" if days == 0 else f"in {days} days", delta_color="off", delta_arrow="off")
    c[1].metric("Priced for it", f"{a['Move (bp)']:+.0f}bp", f"{a['Share of 25bp']:.0f}% of 25bp", delta_color="off", delta_arrow="off")
    peak = now.loc[now["Rate after"].idxmax()]
    c[2].metric("Peak priced", f"{peak['Rate after']:.2f}%", f"{peak['Meeting']:%b %Y}", delta_color="off", delta_arrow="off")
    if week is not None and not week.empty:
        j = now.merge(week[["Meeting", "Rate after"]], on="Meeting", suffixes=("", " wk"))
        if not j.empty:
            chg = (j["Rate after"].iloc[-1] - j["Rate after wk"].iloc[-1]) * 100
            c[3].metric(f"{j['Meeting'].iloc[-1]:%b %Y} vs a week ago", f"{chg:+.0f}bp", delta_color="off")
    st.plotly_chart(_chart(now, week, start, f"{name}: priced after each meeting"), width="stretch")
    out = now.copy()
    if week is not None and not week.empty:
        out = out.merge(week[["Meeting", "Rate after"]].rename(columns={"Rate after": "A week ago"}), on="Meeting", how="left")
        out["1w change (bp)"] = ((out["Rate after"] - out["A week ago"]) * 100).round(1)
    out["Meeting"] = out["Meeting"].dt.strftime("%a %d %b %Y")
    st.dataframe(out, hide_index=True, width="stretch", row_height=28)
    when = f"{start_when:%d %b}" if start_when is not None else "n/a"
    st.caption(f"Start: {name} at {start:.3f}% ({when}). {policy_note} {method}")


tab_boe, tab_ecb, tab_fed = st.tabs(["🇬🇧 Bank of England", "🇪🇺 ECB", "🇺🇸 Fed"])

with tab_boe:
    sonia, when = _overnight("UK_SONIA")
    if sonia is None and D.last(master, "UK_BANK_RATE")[0] is not None:
        sonia, when = D.last(master, "UK_BANK_RATE")[0] - 0.015, D.last(master, "UK_BANK_RATE")[1]
        st.caption("The SONIA fixing has not loaded, so the path starts from Bank Rate less 1.5bp, its usual gap.")
    if sonia is None:
        st.warning("SONIA has not loaded, so the path has no starting point. Refresh the data.")
    else:
        ois = D.boe_ois_short()
        fit = M.from_fitted("BoE", ois.iloc[-1], ois.index[-1].date(), sonia) if not ois.empty else pd.DataFrame()
        now = M.merge(M.from_traded("BoE", meet, today, sonia), fit, "BoE", today, sonia)
        wk_day = (pd.Timestamp(today) - pd.Timedelta(days=7)).date()
        old = ois[ois.index <= pd.Timestamp(wk_day)]
        fit_w = M.from_fitted("BoE", old.iloc[-1], old.index[-1].date(), sonia) if not old.empty else pd.DataFrame()
        week = M.merge(M.from_traded("BoE", meet, wk_day, sonia), fit_w, "BoE", wk_day, sonia)
        if not week.empty:
            week = week[week["Meeting"] >= pd.Timestamp(today)]
        bank_rate, _ = D.last(master, "UK_BANK_RATE")
        note = f"Bank Rate is {bank_rate:.2f}%, and SONIA fixes about {(bank_rate - sonia) * 100:.0f}bp under it." if bank_rate else ""
        _show("BoE", now, week, sonia, when, "SONIA", note,
              "Rows marked traded are MPC-dated SONIA swaps reported to DTCC's repository; the rest are steps on "
              "the Bank's fitted SONIA curve, which is good to two or three basis points at this end and a day behind.")

with tab_ecb:
    estr, when = _overnight("EU_ESTR")
    if estr is None and D.last(master, "ECB_RATE")[0] is not None:
        estr, when = D.last(master, "ECB_RATE")[0] - 0.057, D.last(master, "ECB_RATE")[1]
        st.caption("The €STR fixing has not loaded (the ECB's data portal is slow today), so the path starts from the deposit rate less 5.7bp, its usual gap.")
    if estr is None:
        st.warning("€STR has not loaded, so the path has no starting point. Refresh the data.")
    else:
        now = M.from_traded("ECB", meet, today, estr)
        wk_day = (pd.Timestamp(today) - pd.Timedelta(days=7)).date()
        week = M.from_traded("ECB", meet, wk_day, estr)
        if not week.empty:
            week = week[week["Meeting"] >= pd.Timestamp(today)]
        dfr, _ = D.last(master, "ECB_RATE")
        note = f"The deposit rate is {dfr:.2f}%, and €STR fixes about {(dfr - estr) * 100:.0f}bp under it." if dfr else ""
        _show("ECB", now, week, estr, when, "€STR", note,
              "Every row is an ECB-dated €STR swap reported to DTCC's repository. A decision takes effect at the "
              "start of the next reserve maintenance period, about a week after the meeting. A meeting with no "
              "row had no swap trade in the last few days.")

with tab_fed:
    effr, when = _overnight("EFFR", "DFF")
    strip = D.fed_funds()
    if effr is None or strip.empty:
        st.warning("Fed funds futures or the effective rate have not loaded. Yahoo may be rate-limiting; try again in a minute.")
    else:
        now = M.from_fed_funds(strip, today, effr, "rate")
        week = M.from_fed_funds(strip, today, effr, "week_rate")
        _show("Fed", now, week, effr, when, "Fed funds",
              "The target range is 25bp wide and the effective rate sits inside it.",
              "From CME fed funds futures (delayed about ten minutes, via Yahoo). Each contract settles on its "
              "month's average effective rate; a meeting month is split into the days before and after the decision.")
        t = M.from_traded("Fed", meet, today, D.last(master, "SOFR", effr)[0])
        if not t.empty:
            with st.expander("Cross-check: FOMC-dated SOFR swaps that traded"):
                t["Meeting"] = t["Meeting"].dt.strftime("%a %d %b %Y")
                st.dataframe(t[["Meeting", "Rate after", "Source"]], hide_index=True, width="stretch")
                st.caption("SOFR, not fed funds: it fixes a few basis points above the effective rate.")

with st.expander("Every meeting-dated swap in the store"):
    if meet.empty:
        st.info("The swap store is empty. It fills on the next data refresh.")
    else:
        recent = meet[meet["day"] >= meet["day"].max() - pd.Timedelta(days=7)].sort_values(["day", "index", "start"], ascending=[False, True, True])
        st.dataframe(recent.assign(notional=(recent["notional"] / 1e9).round(2)).rename(columns={"notional": "notional (bn)"}),
                     hide_index=True, width="stretch")
