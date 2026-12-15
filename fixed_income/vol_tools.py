"""
vol_tools.py — Realised-vol analytics on the forward curve, on public curves.

Everything here runs on realised data. No public source gives swaption implied vol by expiry and
tail, so where a method needs it (option expected returns, conditional curves) the implied figure is
typed in from a screen and the realised side is what this module supplies. The one public implied
gauge is the MOVE index (one-month implied vol on a basket of US Treasuries): implied_vs_realised
sets it against realised vol on the same basket, and implied_estimate scales it to a single forward
as a labelled starting point.

    implied_vs_realised    the MOVE index against realised vol on its own basket (2y/5y/10y/30y)
    implied_estimate       MOVE scaled to one forward by relative realised vol: an estimate, not a quote
    realised_vol_grid      realised vol of every forward (5d/20d/60d), and the highest-vol points
    vol_of_vol             the vol of a rolling realised vol: how unstable the vol itself is
    realised_correlation   correlation of daily moves between forwards (midcurves: forward vs spot)
    option_expected_return expected return of a delta-hedged option from realised vs implied vol
    hedged_pricer          a structure's historical P&L with a regression hedge, against unhedged
    conditional_curve      a conditional steepener/flattener (two payers or two receivers) priced on
                           historical vol and correlation, with its effective curve strike and a
                           scenario grid
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .frontier import ANNUAL, ForwardBook, _combine


def _rms(chg_bp: pd.DataFrame | pd.Series, w: int):
    return np.sqrt((chg_bp ** 2).tail(w).mean() * ANNUAL)


MOVE_WEIGHTS = {"2Y": 0.2, "5Y": 0.2, "10Y": 0.4, "30Y": 0.2}   # the MOVE index's own basket


def move_basket_realised(yields_pct: pd.DataFrame, window: int = 21) -> pd.Series:
    """Realised vol (bp a year) on the MOVE basket: the same 20/20/40/20 weights on the rolling
    realised vol of the 2y, 5y, 10y and 30y par yields. One month (21 days) matches MOVE's expiry."""
    d = yields_pct[list(MOVE_WEIGHTS)].dropna().diff().dropna() * 100.0
    rv = np.sqrt((d ** 2).rolling(window).mean() * ANNUAL)
    return (rv * pd.Series(MOVE_WEIGHTS)).sum(axis=1, min_count=len(MOVE_WEIGHTS)).dropna()


def implied_vs_realised(move: pd.Series, yields_pct: pd.DataFrame, window: int = 21) -> dict:
    """MOVE (implied, bp a year) against realised vol on the same basket. Returns the joined series,
    the latest of each, the ratio and where the ratio sits in its last year, and the average gap
    between implied and the vol realised over the following month (what selling the basket's vol has
    paid over the last year of completed months)."""
    rv = move_basket_realised(yields_pct, window)
    df = pd.DataFrame({"Implied": move, "Realised": rv}).dropna()
    if len(df) < 30:
        return {"error": "Not enough overlapping MOVE and yield history."}
    df["Ratio"] = df["Implied"] / df["Realised"]
    ahead = rv.shift(-window).reindex(df.index)          # the vol realised over the month after each day
    prem = (df["Implied"] - ahead).dropna().tail(ANNUAL)
    last = df.iloc[-1]
    yr = df["Ratio"].tail(ANNUAL)
    return {"asof": str(df.index[-1].date()), "implied": float(last["Implied"]), "realised": float(last["Realised"]),
            "ratio": float(last["Ratio"]), "ratio_pctile_1y": float((yr < last["Ratio"]).mean() * 100),
            "ratio_avg_1y": float(yr.mean()), "premium_avg_1y": float(prem.mean()) if len(prem) else np.nan,
            "premium_hit_1y": float((prem > 0).mean() * 100) if len(prem) else np.nan, "series": df}


def implied_estimate(ivr: dict, forward_realised_bp: float) -> float | None:
    """A starting implied vol for one US forward: MOVE times the forward's realised vol over the MOVE
    basket's realised vol (same window). It assumes the forward's implied-to-realised ratio matches the
    basket's, which no public data can confirm. An estimate to overwrite from a screen, never a quote."""
    if "error" in ivr or not (ivr.get("realised") and forward_realised_bp and forward_realised_bp > 0):
        return None
    return float(ivr["implied"] * forward_realised_bp / ivr["realised"])


def realised_vol_grid(book: ForwardBook, windows=(5, 20, 60)) -> pd.DataFrame:
    """Realised vol (bp a year, root mean square of daily changes) of every forward in the book, for
    each window, with the start and tail split out for a start × tail heatmap."""
    chg = book.levels.diff() * 100.0
    out = pd.DataFrame({f"Vol{w}": _rms(chg, w) for w in windows})
    if book.jac is not None and book.step_bp:      # a rounded curve (Treasury.gov): take the rounding noise out
        for c in out.columns:
            out[c] = [float(np.sqrt(book.clean_var(v ** 2 / ANNUAL, {k: 1.0})[0] * ANNUAL)) for k, v in out[c].items()]
    st = [n.rstrip("y").split("y") for n in out.index]
    out.insert(0, "Start", [int(a) for a, _ in st])
    out.insert(1, "Tail", [int(b) for _, b in st])
    out["Change20v60"] = out.get("Vol20", np.nan) - out.get("Vol60", np.nan)
    return out.sort_values(["Start", "Tail"])


def vol_of_vol(series_pct: pd.Series, vol_window: int = 20, vov_window: int = 60) -> dict:
    """How unstable the realised vol is. Rolling realised vol (bp a year) over vol_window days; its
    vol of vol is the annualised standard deviation of the daily log changes of that series over
    vov_window days. Also where today's vol sits in its 1y range."""
    chg = series_pct.diff() * 100.0
    rv = np.sqrt((chg ** 2).rolling(vol_window).mean() * ANNUAL).dropna()
    lr = np.log(rv.where(rv > 0)).diff().dropna()
    vov = float(lr.tail(vov_window).std() * math.sqrt(ANNUAL)) if len(lr) > vov_window else np.nan
    tail = rv.tail(ANNUAL)
    return {"realised_vol": float(rv.iloc[-1]) if len(rv) else np.nan,
            "vol_of_vol": vov,
            "vol_pctile_1y": float((tail < rv.iloc[-1]).mean() * 100) if len(tail) else np.nan,
            "vol_min_1y": float(tail.min()) if len(tail) else np.nan,
            "vol_max_1y": float(tail.max()) if len(tail) else np.nan,
            "series": rv}


def realised_correlation(book: ForwardBook, names: list[str] | None = None, window: int = 60) -> pd.DataFrame:
    """Correlation of daily moves between forwards over the window."""
    lv = book.levels[names] if names else book.levels
    return lv.diff().tail(window).corr()


def option_expected_return(realised_bp: float, implied_bp: float, expiry_years: float) -> dict:
    """A delta-hedged long option earns roughly vega × (realised − implied) vol; its premium is
    proportional to implied vol × √T. So, as a share of premium over its life,
        expected return ≈ realised / implied − 1
    annualised by 1/T, and a breakeven: the implied vol at which the option is fair is the realised.
    Positive means buying optionality is cheap against what the forward has been realising."""
    if not (implied_bp and implied_bp > 0 and expiry_years > 0):
        return {"exp_return": np.nan, "exp_return_ann": np.nan, "ratio": np.nan}
    r = realised_bp / implied_bp
    return {"ratio": r, "exp_return": r - 1.0, "exp_return_ann": (r - 1.0) / expiry_years,
            "breakeven_implied_bp": realised_bp}


def hedged_pricer(book: ForwardBook, trade: dict, hedge: dict, window: int = 120, side: str = "Rcv",
                  rolling: bool = True) -> pd.DataFrame:
    """Daily P&L (bp per unit of DV01) of a structure, unhedged and hedged with another structure by
    regression: hedge ratio β = cov(Δtrade, Δhedge)/var(Δhedge), re-estimated each day on the past
    `window` days (rolling) or once on the last `window` days. Hedged P&L = sign·(Δtrade − β·Δhedge).
    Legs are {forward: weight}; Rcv gains when the level falls."""
    lv = book.levels * 100.0
    t, h = _combine(lv, trade["legs"] if "legs" in trade else trade), _combine(lv, hedge["legs"] if "legs" in hedge else hedge)
    dt, dh = t.diff(), h.diff()
    if rolling:
        beta = (dt.rolling(window).cov(dh) / dh.rolling(window).var()).shift(1)
    else:
        x = pd.concat([dt, dh], axis=1).dropna().tail(window)
        b = float(np.cov(x.iloc[:, 0], x.iloc[:, 1])[0, 1] / x.iloc[:, 1].var()) if len(x) > 20 else 0.0
        beta = pd.Series(b, index=dt.index)
    sgn = -1.0 if side == "Rcv" else 1.0
    out = pd.DataFrame({"Level": t, "Hedge": h, "Beta": beta, "PnL": sgn * dt, "PnL_Hedged": sgn * (dt - beta * dh)}).dropna()
    out["Cum"] = out["PnL"].cumsum()
    out["Cum_Hedged"] = out["PnL_Hedged"].cumsum()
    return out


def pnl_stats(pnl: pd.Series) -> dict:
    """Annualised mean, vol, Sharpe and max drawdown of a daily P&L series (bp)."""
    p = pnl.dropna()
    if len(p) < 20:
        return {}
    cum = p.cumsum()
    vol = float(p.std() * math.sqrt(ANNUAL))
    return {"mean_ann": float(p.mean() * ANNUAL), "vol_ann": vol,
            "sharpe": float(p.mean() * ANNUAL / vol) if vol > 0 else np.nan,
            "max_drawdown": float((cum - cum.cummax()).min()), "total": float(cum.iloc[-1])}


def _bachelier(f: float, k: float, vol_bp_yr: float, t: float, payer: bool) -> float:
    """Normal-model option value in bp of the underlying rate (per unit annuity)."""
    sd = vol_bp_yr * math.sqrt(max(t, 1e-9))
    d = (f - k) / sd if sd > 0 else 0.0
    nd = 0.5 * (1 + math.erf(d / math.sqrt(2)))
    pdf = math.exp(-0.5 * d * d) / math.sqrt(2 * math.pi)
    return ((f - k) * nd + sd * pdf) if payer else ((k - f) * (1 - nd) + sd * pdf)


def conditional_curve(book: ForwardBook, short_leg: str, long_leg: str, expiry_years: float,
                      payers: bool = True, strike_offset_bp: tuple[float, float] = (0.0, 0.0),
                      vols_bp: tuple[float, float] | None = None, window: int = 60,
                      n_paths: int = 20000, seed: int = 7) -> dict:
    """A conditional curve trade: buy the option on one forward and sell the same option on the other,
    weighted to equal DV01, priced on historical vol and correlation (or vols M types in).

    payers=True with the long leg bought is the conditional bear steepener: it only pays in a
    selloff, where it is a steepener; in a rally both payers expire. payers=False with the long leg
    bought (receivers) is the conditional bull flattener.

    Returns the leg premiums (bp), the net premium, the effective curve strike (the curve level the
    trade needs at expiry once premium is counted, in the exercised region), the realised correlation,
    and a Monte Carlo grid of expected P&L by level move and curve move at expiry."""
    lv = book.levels * 100.0
    fs, fl = float(lv[short_leg].iloc[-1]), float(lv[long_leg].iloc[-1])
    chg = lv[[short_leg, long_leg]].diff().tail(window).dropna()
    vs, vl = vols_bp or (float(_rms(chg[short_leg], window)), float(_rms(chg[long_leg], window)))
    rho = float(chg.corr().iloc[0, 1])
    ks, kl = fs + strike_offset_bp[0], fl + strike_offset_bp[1]
    ps = _bachelier(fs, ks, vs, expiry_years, payers)
    pl = _bachelier(fl, kl, vl, expiry_years, payers)
    net = pl - ps                                    # long the long-leg option, short the short-leg one
    sign = 1.0 if payers else -1.0
    eff_strike = (kl - ks) + sign * net              # curve level (bp) needed at expiry to break even
    rng = np.random.default_rng(seed)
    z1 = rng.standard_normal(n_paths)
    z2 = rho * z1 + math.sqrt(max(1 - rho ** 2, 0)) * rng.standard_normal(n_paths)
    T = math.sqrt(expiry_years)
    sT, lT = fs + vs * T * z1, fl + vl * T * z2
    pay = (np.maximum(lT - kl, 0) - np.maximum(sT - ks, 0)) if payers else (np.maximum(kl - lT, 0) - np.maximum(ks - sT, 0))
    pnl = pay - net
    lvl_move = (sT + lT) / 2 - (fs + fl) / 2
    crv_move = (lT - sT) - (fl - fs)
    lb = np.arange(-150, 151, 50)
    cb = np.arange(-60, 61, 20)
    grid = pd.DataFrame(index=[f"{c:+d}" for c in cb], columns=[f"{x:+d}" for x in lb], dtype=float)
    for x in lb:
        for c in cb:
            m = (np.abs(lvl_move - x) <= 25) & (np.abs(crv_move - c) <= 10)
            grid.loc[f"{c:+d}", f"{x:+d}"] = float(pnl[m].mean()) if m.sum() >= 30 else np.nan
    # outcome at exact scenario (no noise): the payoff if the level and curve move by exactly x and c
    exact = pd.DataFrame(index=grid.index, columns=grid.columns, dtype=float)
    for x in lb:
        for c in cb:
            s_, l_ = fs + x - c / 2, fl + x + c / 2
            p_ = (max(l_ - kl, 0) - max(s_ - ks, 0)) if payers else (max(kl - l_, 0) - max(ks - s_, 0))
            exact.loc[f"{c:+d}", f"{x:+d}"] = p_ - net
    return {"short_leg": short_leg, "long_leg": long_leg, "expiry_years": expiry_years, "payers": payers,
            "fwd_short": fs, "fwd_long": fl, "curve_now": fl - fs, "strike_short": ks, "strike_long": kl,
            "vol_short": vs, "vol_long": vl, "correlation": rho,
            "premium_short": ps, "premium_long": pl, "net_premium": net, "effective_curve_strike": eff_strike,
            "mc_mean_pnl": float(pnl.mean()), "mc_p_win": float((pnl > 0).mean()),
            "grid_mc": grid, "grid_exact": exact}
