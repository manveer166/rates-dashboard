"""
frontier_sections.py — Analysis page sections on the forward curve
(fixed_income.frontier, vol_tools, inflation_fv), on the desk's public curves.

    12. Forward Efficient Frontier      13. Vol, Vol of Vol & Correlation
    14. Hedged Historical Pricer        15. Conditional Curves (HV)
    16. Breakevens vs Oil

Curves, when this runs on the Mac next to the agents: US on the Treasury.gov par curve at its quoted
tenors (same day), then the official fitted curves at every maturity (agent/curves.py): USFED (Fed
staff curve, 2y to 10y, about a week behind), UK (BoE gilts), UKOIS (BoE SONIA OIS) and EU (ECB AAA).
Elsewhere: the dashboard's US Treasury data. Sources and checks: the app's Data sources page.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
TYPES = ["Outright", "Curve", "Fly", "Curve*", "Fly*"]
COLOURS = {"Outright": "#94A8C9", "Curve": "#4C8BF5", "Fly": "#E9A23B", "Curve*": "#1E3A6E", "Fly*": "#B32316"}
NOTE = ("Forwards run between the curve's quoted points only (3y2y, 7y3y, 10y10y …): Treasury.gov quotes ten tenors "
        "and nothing in between, so finer forwards would be interpolation. The curve is a natural cubic spline through "
        "the quoted par yields, bootstrapped quarterly. Treasury rounds its yields to the basis point, which is worth "
        "about 1bp on a forward between neighbouring tenors.")
CURVE_NOTE = {
    "US": "Treasury.gov par curve, same day. " + NOTE,
    "USFED": "Federal Reserve Board staff fitted Treasury curve (Gürkaynak, Sack and Wright): every maturity, but about a "
             "week behind and used from 2y to 10y only (beyond that its daily fit adds vol of its own).",
    "UK": "Bank of England fitted gilt curve: every maturity, published the next business day.",
    "UKOIS": "Bank of England SONIA OIS curve: the one true swap curve with a public source. Every maturity to 25y, "
             "published the next business day.",
    "EU": "ECB AAA euro-area government curve, rebuilt from the ECB's daily Svensson parameters: every maturity, "
          "published the next business day.",
}


def _ord(x: float) -> str:
    n = int(round(x))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _curve_meta() -> dict:
    try:
        import json
        return json.loads((ROOT / "agent_data" / "curves" / "meta.json").read_text()).get("markets", {})
    except Exception:
        return {}


def _source_line(m: str, book) -> None:
    """Which curve this is, its as-of date and any caveat on today's data."""
    asof = book.levels.index[-1]
    late = int(np.busday_count(asof.date(), pd.Timestamp.today().date()))
    st.caption(f"**{m}, as of {asof:%a %d %b %Y}**" + (f" ({late} business days ago)" if late > 2 else "") + ". "
               + CURVE_NOTE.get(m, ""))
    cav = _curve_meta().get(m, {}).get("caveat")
    if cav:
        st.warning(cav)


def _fitted_curves() -> dict:
    """The official fitted curves from the desk's store (only on the Mac, next to the agents)."""
    try:
        import sys
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from agent import curves
        return curves.load_all()
    except Exception:
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def _desk_history() -> pd.DataFrame | None:
    p = ROOT / "agent_data" / "history.parquet"
    try:
        return pd.read_parquet(p) if p.exists() else None
    except Exception:
        return None


@st.cache_resource(ttl=3600, show_spinner="Building the forward curves…")
def _books(_fi, master_key: int, _master: pd.DataFrame):
    h = _desk_history()
    if h is None:
        curves = _fi.frontier.curves_from_master(_master)
    else:
        fitted = _fitted_curves()
        # with the fitted curves, US stays on Treasury.gov tenors; without them, fall back to the par history
        curves = (_fi.frontier.curves_from_history(h, markets=("US",)) | fitted) if fitted \
            else _fi.frontier.curves_from_history(h)
    return {m: _fi.frontier.book_for(c, m) for m, c in curves.items() if len(c) > 60}


@st.cache_data(ttl=3600, show_spinner="Scanning the frontier…")
def _scan(_fi, _book, market: str, asof: str, iso: bool):
    t = _fi.frontier.scan(_book, with_iso=iso)
    o = _fi.frontier.opportunity_set(_book)
    return t, o, _fi.frontier.summary(t, o)


def _pick_market(books: dict, key: str) -> str | None:
    if not books:
        st.warning("No curve history found: refresh the data, or run the agents on this Mac for UK and euro curves.")
        return None
    mk = list(books)
    return st.radio("Market", mk, horizontal=True, key=key) if len(mk) > 1 else mk[0]


def _layout(fig, theme, title, x, y, h=460):
    fig.update_layout(template=theme, title=title, xaxis_title=x, yaxis_title=y, height=h,
                      margin=dict(l=40, r=20, t=50, b=40), legend=dict(orientation="h", y=-0.18))
    return fig


# ── 12 ────────────────────────────────────────────────────────────────────

def render_frontier(fi, df: pd.DataFrame, theme) -> None:
    books = _books(fi, len(df), df)
    m = _pick_market(books, "ef_mkt")
    if not m:
        return
    book = books[m]
    _source_line(m, book)
    c1, c2, c3 = st.columns([2, 1, 1])
    types = c1.multiselect("Show", TYPES, default=TYPES, key="ef_types")
    win = c2.radio("Risk window", ["Vol20", "Vol60", "Vol120"], index=1, horizontal=True, key="ef_win")
    iso = c3.toggle("Iso-vol packages", value=True, key="ef_iso",
                    help="Curves and flies weighted so each leg carries the same realised vol (marked *).")
    t, opp, summ = _scan(fi, book, m, str(book.levels.index[-1].date()), iso)
    t = t[t["Type"].isin(types)].copy()
    sh = {"Vol20": "Sharpe20", "Vol60": "Sharpe60", "Vol120": "Sharpe120"}[win]
    t["Frontier"] = fi.frontier.efficient_frontier(t, risk=win)

    k = st.columns(4)
    k[0].metric("Best Expected Sharpe", f"{t[sh].max():.2f}" if len(t) else "–")
    if "opportunity_pctile" in summ:
        k[1].metric("Opportunity set", f"{_ord(summ['opportunity_pctile'])} pctile",
                    help="Today's best Expected Sharpe against its month-end history over 3 years: a sizing gauge.")
    k[2].metric("Environment", summ.get("environment", "–").capitalize(),
                help="Whether carry or convexity makes up most of the expected return of the best trades.")
    k[3].metric("Structures", f"{len(t)}", f"{int(t['Frontier'].sum())} on the frontier")

    fig = go.Figure()
    for ty in types:
        s = t[t["Type"] == ty]
        fig.add_trace(go.Scatter(x=s[win], y=s["ERet"], mode="markers", name=ty,
                                 marker=dict(size=8, color=COLOURS[ty], opacity=0.75),
                                 text=s["Trade"], customdata=np.stack([s[sh], s["Z_Side"], s["Carry"], s["Convexity"]], -1),
                                 hovertemplate="%{text}<br>Risk %{x:.0f}bp · E[Ret] %{y:.1f}bp<br>Sharpe %{customdata[0]:.2f} · "
                                               "entry z %{customdata[1]:.2f}<br>carry %{customdata[2]:.1f} · convexity %{customdata[3]:.1f}<extra></extra>"))
    f = t[t["Frontier"]].sort_values(win)
    fig.add_trace(go.Scatter(x=f[win], y=f["ERet"], mode="lines", name="Efficient frontier", line=dict(color="#2E7D32", width=2)))
    st.plotly_chart(_layout(fig, theme, f"{m}: expected return (carry + convexity) against risk", f"Realised vol, bp a year ({win[3:]}d)",
                            "Expected return, bp a year"), width="stretch")

    fig2 = go.Figure()
    for ty in types:
        s = t[t["Type"] == ty]
        fig2.add_trace(go.Scatter(x=s["Z"], y=s["Sharpe_Rcv"], mode="markers", name=ty, text=s["Structure"],
                                  marker=dict(size=8, color=COLOURS[ty], opacity=0.75),
                                  hovertemplate="%{text}<br>entry z %{x:.2f} · receiver Sharpe %{y:.2f}<extra></extra>"))
    fig2.add_hline(y=0, line_color="#999", line_width=1)
    fig2.add_vline(x=0, line_color="#999", line_width=1)
    st.plotly_chart(_layout(fig2, theme, "Expected Sharpe against entry level: receive top right, pay bottom left",
                            "Entry level, z (level − 1y mean, in vols)", "Expected Sharpe to receive"), width="stretch")

    show = t.sort_values(sh, ascending=False).head(30)
    cols = ["Trade", "Type", "Weights", "Level", "Carry", "Convexity", "ERet_Rcv", "Vol20", "Vol60", "Vol120",
            "Sharpe20", "Sharpe60", "Sharpe120", "Z_Side", "Beta10Y", "Frontier"]
    st.dataframe(show[cols].round(2), width="stretch", hide_index=True,
                 column_config={"ERet_Rcv": "E[Ret] rcv", "Z_Side": "Entry z (side)", "Beta10Y": "β to 10y"})

    if len(opp):
        fo = go.Figure()
        for c, col in (("Best", "#B32316"), ("Top5", "#1E3A6E"), ("Median", "#94A8C9")):
            fo.add_trace(go.Scatter(x=opp.index, y=opp[c], name=c, line=dict(color=col)))
        st.plotly_chart(_layout(fo, theme, "Opportunity set: month-end Expected Sharpe (60d), 1:1 and 1:2:1 universe",
                                "", "Expected Sharpe", 340), width="stretch")
    with st.expander("How this works"):
        st.markdown(fi.frontier.__doc__)
        st.caption("Every curve is an official end-of-day print; none is live. Where each comes from, how fresh it is and "
                   "the checks run on it: the Data sources page in the Macro Manv app.")


# ── 13 ────────────────────────────────────────────────────────────────────

def render_vol(fi, df: pd.DataFrame, theme) -> None:
    books = _books(fi, len(df), df)
    m = _pick_market(books, "vol_mkt")
    if not m:
        return
    book = books[m]
    _source_line(m, book)
    g = fi.vol_tools.realised_vol_grid(book)
    w = st.radio("Window", ["Vol5", "Vol20", "Vol60"], index=1, horizontal=True, key="vol_w")
    piv = g.pivot_table(index="Start", columns="Tail", values=w)
    fig = go.Figure(go.Heatmap(z=piv.values, x=[f"{c}y" for c in piv.columns], y=[f"{r}y" for r in piv.index],
                               colorscale="Blues", text=np.round(piv.values, 0), texttemplate="%{text}",
                               hovertemplate="%{y}%{x}: %{z:.0f}bp<extra></extra>"))
    st.plotly_chart(_layout(fig, theme, f"{m}: realised vol of the forward curve ({w[3:]}d, bp a year)", "Tail", "Start", 420),
                    width="stretch")
    st.caption("Highest realised vol right now: " + ", ".join(f"{i} {v:.0f}bp" for i, v in g[w].nlargest(5).items()))

    c1, c2 = st.columns(2)
    fwd = c1.selectbox("Vol of vol for", list(book.levels.columns),
                       index=list(book.levels.columns).index("10y10y") if "10y10y" in book.levels.columns else 0, key="vov_f")
    vv = fi.vol_tools.vol_of_vol(book.levels[fwd])
    c2.metric(f"{fwd} realised vol (20d)", f"{vv['realised_vol']:.0f}bp",
              f"vol of vol {vv['vol_of_vol']:.0%} · {_ord(vv['vol_pctile_1y'])} pctile of 1y")
    fv = go.Figure(go.Scatter(x=vv["series"].index, y=vv["series"], line=dict(color="#1E3A6E")))
    st.plotly_chart(_layout(fv, theme, f"{fwd}: rolling 20d realised vol", "", "bp a year", 300), width="stretch")

    sel = st.multiselect("Correlation of daily moves (60d)", list(book.levels.columns),
                         default=[c for c in ["1y1y", "2y1y", "5y5y", "10y10y", "20y10y"] if c in book.levels.columns], key="corr_sel")
    if len(sel) >= 2:
        cm = fi.vol_tools.realised_correlation(book, sel)
        fc = go.Figure(go.Heatmap(z=cm.values, x=cm.columns, y=cm.index, zmin=-1, zmax=1, colorscale="RdBu",
                                  text=np.round(cm.values, 2), texttemplate="%{text}"))
        st.plotly_chart(_layout(fc, theme, "Realised correlation", "", "", 380), width="stretch")

    ivr = _implied_panel(fi, theme)

    st.subheader("Option expected return against implied")
    e1, e2, e3 = st.columns(3)
    of = e1.selectbox("Forward", list(book.levels.columns),
                      index=list(book.levels.columns).index(fwd) if fwd in book.levels.columns else 0, key="opt_f")
    real = float(g.loc[of, "Vol20"])
    est = fi.vol_tools.implied_estimate(ivr, real) if (ivr and m in ("US", "USFED")) else None
    iv = e2.number_input("Implied vol, bp a year", min_value=1.0, value=float(round(est if est else g.loc[of, "Vol60"])),
                         key=f"opt_iv_{m}_{of}")
    ex = e3.number_input("Expiry, years", min_value=0.08, value=1.0, step=0.25, key="opt_ex")
    if est:
        st.caption(f"The implied vol starts at **{est:.0f}bp, an estimate**: MOVE ({ivr['implied']:.0f}) times this forward's "
                   f"20d realised vol ({real:.0f}bp) over the MOVE basket's ({ivr['realised']:.0f}bp). It assumes this forward "
                   "trades at the basket's implied-to-realised ratio, which no public data can confirm. Overwrite it with the "
                   "level from a screen.")
    else:
        st.caption("No public implied vol exists for this market, so the box starts at the 60d realised vol (ratio 1). "
                   "Type the implied normal vol from a screen.")
    r = fi.vol_tools.option_expected_return(float(g.loc[of, "Vol60"]), iv, ex)
    st.write(f"Realised 60d {g.loc[of, 'Vol60']:.0f}bp against implied {iv:.0f}bp: ratio {r['ratio']:.2f}, "
             f"expected return {r['exp_return']:+.0%} of premium ({r['exp_return_ann']:+.0%} a year). "
             + ("Buying optionality looks cheap against what the forward has realised." if r["exp_return"] > 0
                else "Selling optionality looks better paid than buying it."))
    st.caption("Expected return of a delta-hedged option ≈ realised / implied − 1 over its life; the breakeven implied vol "
               "is the realised.")


def _implied_panel(fi, theme) -> dict | None:
    """The public implied-vol gauges: MOVE against realised vol on its own basket, and Cboe's VXTLT."""
    h = _desk_history()
    if h is None or "US_MOVE" not in h.columns or h["US_MOVE"].dropna().empty:
        st.caption("No implied vol in the data yet: pull the data from the app's Data sources page (MOVE and Cboe VXTLT).")
        return None
    st.subheader("Implied against realised: the MOVE index")
    y = h[["US_2Y", "US_5Y", "US_10Y", "US_30Y"]].rename(columns=lambda c: c.split("_")[1])
    ivr = fi.vol_tools.implied_vs_realised(h["US_MOVE"].dropna(), y)
    if "error" in ivr:
        st.info(ivr["error"])
        return None
    k = st.columns(4)
    k[0].metric("MOVE (1m implied)", f"{ivr['implied']:.0f}bp", f"as of {ivr['asof']}", delta_color="off")
    k[1].metric("Realised, same basket (21d)", f"{ivr['realised']:.0f}bp")
    k[2].metric("Implied / realised", f"{ivr['ratio']:.2f}", f"{_ord(ivr['ratio_pctile_1y'])} pctile of 1y · avg {ivr['ratio_avg_1y']:.2f}",
                delta_color="off")
    if np.isfinite(ivr["premium_avg_1y"]):
        k[3].metric("Implied − next month's realised", f"{ivr['premium_avg_1y']:+.0f}bp",
                    f"implied was higher {ivr['premium_hit_1y']:.0f}% of days (1y)", delta_color="off")
    sr = ivr["series"].tail(520)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sr.index, y=sr["Implied"], name="MOVE (implied)", line=dict(color="#1E3A6E", width=2)))
    fig.add_trace(go.Scatter(x=sr.index, y=sr["Realised"], name="Realised on the MOVE basket (21d)", line=dict(color="#E9A23B", width=2)))
    st.plotly_chart(_layout(fig, theme, "US rates vol: implied (MOVE) against realised on the same basket", "", "bp a year", 340),
                    width="stretch")
    note = ("MOVE: ICE BofA index of one-month implied normal vol on 2y, 5y, 10y and 30y Treasuries, weighted 20/20/40/20. "
            "Realised: the same weights on the 21d realised vol of the Treasury.gov par yields. MOVE comes from Yahoo Finance's "
            "copy (ICE has no free feed), so it is unofficial; it is one number for the whole US curve.")
    if "US_VXTLT" in h.columns and not h["US_VXTLT"].dropna().empty:
        v = h["US_VXTLT"].dropna()
        yr = v.tail(252)
        note += (f" Cboe VXTLT (official; implied vol on the 20y+ Treasury ETF, % of price) is {v.iloc[-1]:.1f} as of "
                 f"{v.index[-1]:%d %b}, the {_ord((yr < v.iloc[-1]).mean() * 100)} percentile of its last year.")
    st.caption(note)
    return ivr


# ── 14 ────────────────────────────────────────────────────────────────────

def render_hedged(fi, df: pd.DataFrame, theme) -> None:
    books = _books(fi, len(df), df)
    m = _pick_market(books, "hp_mkt")
    if not m:
        return
    book = books[m]
    _source_line(m, book)
    names = list(book.levels.columns)
    sts = fi.frontier.structures(names)
    labels = [s["name"] for s in sts]
    c1, c2 = st.columns(2)
    trade = c1.selectbox("Trade", labels, index=labels.index("2y1y-10y10y") if "2y1y-10y10y" in labels else 0, key="hp_t")
    hedge = c2.selectbox("Hedge with", names, index=names.index("10y10y") if "10y10y" in names else 0, key="hp_h")
    c3, c4, c5 = st.columns(3)
    side = c3.radio("Side", ["Rcv", "Pay"], horizontal=True, key="hp_side", help="Rcv gains when the level falls.")
    win = c4.slider("Regression window, days", 40, 260, 120, 20, key="hp_w")
    roll = c5.toggle("Re-estimate daily", value=True, key="hp_roll")
    legs = next(s["legs"] for s in sts if s["name"] == trade)
    hp = fi.vol_tools.hedged_pricer(book, legs, {hedge: 1.0}, window=win, side=side, rolling=roll)
    if hp.empty:
        st.info("Not enough history for that window.")
        return
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hp.index, y=hp["Cum"], name="Unhedged", line=dict(color="#94A8C9")))
    fig.add_trace(go.Scatter(x=hp.index, y=hp["Cum_Hedged"], name=f"Hedged with {hedge}", line=dict(color="#1E3A6E")))
    st.plotly_chart(_layout(fig, theme, f"{side} {trade}: cumulative P&L, bp per unit DV01", "", "bp"), width="stretch")
    stats = pd.DataFrame({"Unhedged": fi.vol_tools.pnl_stats(hp["PnL"]), "Hedged": fi.vol_tools.pnl_stats(hp["PnL_Hedged"])}).T
    st.dataframe(stats.round(2), width="stretch")
    st.caption(f"Hedge ratio today: {hp['Beta'].iloc[-1]:.2f} of {hedge} per unit of the trade.")


# ── 15 ────────────────────────────────────────────────────────────────────

def render_conditional(fi, df: pd.DataFrame, theme) -> None:
    books = _books(fi, len(df), df)
    m = _pick_market(books, "cc_mkt")
    if not m:
        return
    book = books[m]
    _source_line(m, book)
    names = list(book.levels.columns)
    c1, c2, c3, c4 = st.columns(4)
    short = c1.selectbox("Short tail", names, index=names.index("3y7y") if "3y7y" in names else 0, key="cc_s")
    long_ = c2.selectbox("Long tail", names, index=names.index("10y20y") if "10y20y" in names else len(names) - 1, key="cc_l")
    exp = c3.number_input("Expiry, years", 0.25, 10.0, 1.0, 0.25, key="cc_e")
    kind = c4.radio("Options", ["Payers (bear steepener)", "Receivers (bull flattener)"], key="cc_k")
    d1, d2, d3 = st.columns(3)
    ks = d1.number_input("Short strike vs fwd, bp", -100.0, 100.0, 0.0, 5.0, key="cc_ks")
    kl = d2.number_input("Long strike vs fwd, bp", -100.0, 100.0, 0.0, 5.0, key="cc_kl")
    own = d3.toggle("Type in implied vols", value=False, key="cc_own")
    vols = None
    if own:
        v1, v2 = st.columns(2)
        vols = (v1.number_input("Short leg vol, bp", 1.0, 400.0, 70.0, key="cc_v1"),
                v2.number_input("Long leg vol, bp", 1.0, 400.0, 70.0, key="cc_v2"))
    r = fi.vol_tools.conditional_curve(book, short, long_, exp, payers=kind.startswith("Payers"),
                                       strike_offset_bp=(ks, kl), vols_bp=vols)
    k = st.columns(4)
    k[0].metric("Curve now (fwd)", f"{r['curve_now']:.1f}bp")
    k[1].metric("Net premium", f"{r['net_premium']:+.1f}bp", help="Long the long-tail option, short the short-tail one, equal DV01.")
    k[2].metric("Effective curve strike", f"{r['effective_curve_strike']:.1f}bp",
                help="The curve the trade needs at expiry, once premium is counted, if both options are exercised.")
    k[3].metric("Correlation (60d)", f"{r['correlation']:.2f}", f"vols {r['vol_short']:.0f} / {r['vol_long']:.0f}bp")
    for key, title in (("grid_exact", "P&L at expiry by level move (columns) and curve move (rows), bp"),
                       ("grid_mc", "Expected P&L from simulated paths near each scenario, bp")):
        g = r[key].astype(float)
        fig = go.Figure(go.Heatmap(z=g.values, x=g.columns, y=g.index, colorscale="RdYlGn", zmid=0,
                                   text=np.round(g.values, 1), texttemplate="%{text}"))
        st.plotly_chart(_layout(fig, theme, title, "Level move, bp", "Curve move, bp", 380), width="stretch")
    st.caption("Priced with the normal model on historical vol and correlation unless you type implied vols. "
               "No public source gives swaption implied vol by expiry and tail, so treat realised-vol prices as a "
               "reference, not a quote.")


# ── 16 ────────────────────────────────────────────────────────────────────

def render_inflation(fi, df: pd.DataFrame, theme) -> None:
    h = _desk_history()
    series = dict(fi.inflation_fv.SERIES)
    be = {}
    if h is None:
        h = df.rename(columns={"T5YIE": "US_BE_5Y", "T10YIE": "US_BE_10Y", "T5YIFR": "US_BE_5Y5Y",
                               "DCOILBRENTEU": "BRENT", "DTWEXBGS": "USD_BROAD"})
    else:
        try:
            import sys
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from agent import curves
            be = {mk: curves.breakevens(mk) for mk in ("US", "UK")}
            h, series = fi.inflation_fv.with_curves(h, be)
        except Exception:
            be = {}
    win = st.slider("Fit window, days", 126, 1260, 504, 63, key="inf_w")
    tab = fi.inflation_fv.all_fair_values(h, win, series)
    if tab.empty:
        st.info("Needs breakevens and Brent in the data.")
        return
    st.dataframe(tab.round(2), width="stretch", hide_index=True,
                 column_config={"label": "Series", "asof": "As of", "actual_bp": "Actual, bp", "fair_bp": "Fair, bp",
                                "residual_bp": "Residual, bp", "r2": "R²", "signal": "Usable",
                                "oil_beta_bp_per_10pct": "bp per 10% oil", "usd_beta_bp_per_10pct": "bp per 10% dollar"})
    st.caption("US 5y, 10y and 5y5y: Treasury.gov nominal minus TIPS par yields, same day. US 2y and 3y: Federal Reserve "
               "Board staff TIPS curve, about a week behind. UK: Bank of England implied inflation (RPI), fitted against "
               "Brent in sterling. Breakevens carry inflation risk and liquidity premia: they are not inflation swaps, and "
               "no public inflation swap curve exists. Brent (EIA) prints a few days behind, so the latest breakevens are "
               "set against the last oil price published. A row is usable only when oil explains at least "
               f"{fi.inflation_fv.MIN_R2:.0%} of the moves.")
    tgt = st.selectbox("Chart", list(series), format_func=series.get, key="inf_t")
    r = fi.inflation_fv.fair_value(h, tgt, win, label=series[tgt])
    if "error" in r:
        st.info(r["error"])
        return
    if not r["signal"]:
        st.warning(r["note"])
    s = r["series"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=s.index, y=s["Actual"], name="Breakeven", line=dict(color="#1E3A6E")))
    fig.add_trace(go.Scatter(x=s.index, y=s["Fair"], name="Fair value (oil" + (", dollar" if len(r["drivers"]) > 1 else "") + ")",
                             line=dict(color="#E9A23B", dash="dot")))
    st.plotly_chart(_layout(fig, theme, f"{r['label']}: actual against fair value", "", "bp"), width="stretch")
    st.caption(f"As of {r['asof']}. Residual {r['residual_bp']:+.1f}bp (z {r['z']:+.2f}), R² {r['r2']:.2f}; a 10% move in oil is "
               f"worth {r['oil_beta_bp_per_10pct']:+.1f}bp on the fit.")

    cv = {mk: c.dropna(how="all") for mk, c in be.items() if c is not None and len(c)}
    if cv:
        st.subheader("Breakeven curves")
        fc = go.Figure()
        for mk, col in (("US", "#1E3A6E"), ("UK", "#B32316")):
            if mk not in cv:
                continue
            c = cv[mk]
            last = c.iloc[-1].dropna()
            fc.add_trace(go.Scatter(x=[float(x) for x in last.index], y=last.values, name=f"{mk} now ({c.index[-1]:%d %b})",
                                    line=dict(color=col, width=2)))
            if len(c) > 63:
                old3 = c.iloc[-64].dropna()
                fc.add_trace(go.Scatter(x=[float(x) for x in old3.index], y=old3.values, name=f"{mk} three months ago",
                                        line=dict(color=col, width=1.5, dash="dot")))
        st.plotly_chart(_layout(fc, theme, "Inflation priced by maturity", "Maturity, years", "% a year", 360), width="stretch")
        st.caption("US: zero-coupon inflation compensation (CPI) from the Fed staff's fitted TIPS and nominal curves, 2y to 20y. "
                   "UK: Bank of England implied inflation spot curve (RPI), 2.5y to 40y. The two are different price indices, "
                   "so compare shapes and changes, not levels.")
