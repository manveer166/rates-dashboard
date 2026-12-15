"""
inflation_fv.py — Breakevens against oil: wholesale oil feeds the most volatile, heavily weighted
part of the CPI basket (petrol), so regress inflation pricing on the oil price and read the residual
as rich or cheap.

On the desk's public data: US 5y, 10y and 5y5y breakevens (Treasury.gov nominal minus TIPS) against
Brent, with the broad dollar as a second driver when it improves the fit. With the fitted inflation
curves (with_curves) it also covers the short US points oil moves most (2y, 3y: Fed staff TIPS
curve) and UK implied RPI inflation (Bank of England) against Brent in sterling. Over the fit window:

    breakeven_bp = a + b · ln(oil) [+ c · ln(USD broad)]

The residual (today's breakeven minus the fit) says how far breakevens sit from what oil (and the
dollar) explain; its z-score is the residual over the residuals' standard deviation; b/10 is roughly
the bp move in breakevens for a 10% move in oil.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_R2 = 0.3   # below this, oil explains too little for the residual to mean rich or cheap
SERIES = {"US_BE_5Y": "US 5y breakeven", "US_BE_10Y": "US 10y breakeven", "US_BE_5Y5Y": "US 5y5y breakeven"}


def _ols(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    Xc = np.column_stack([np.ones(len(X)), X])
    coef, *_ = np.linalg.lstsq(Xc, y, rcond=None)
    fit = Xc @ coef
    ss = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ((y - fit) ** 2).sum() / ss if ss > 0 else np.nan
    return coef, fit, float(r2)


EXTRA = {"US_BE_2Y": ("US 2y breakeven (Fed curve)", "US", 2.0), "US_BE_3Y": ("US 3y breakeven (Fed curve)", "US", 3.0),
         "UK_BE_5Y": ("UK 5y implied inflation (RPI)", "UK", 5.0), "UK_BE_10Y": ("UK 10y implied inflation (RPI)", "UK", 10.0)}
OIL = {"UK": "BRENT_GBP"}   # UK petrol is priced in sterling


def with_curves(hist: pd.DataFrame, curves: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict]:
    """Add points from the fitted inflation curves ({"US": frame, "UK": frame}, columns = maturity in
    years, values in %) to the history, and Brent in sterling. Returns the frame and the series map
    (column -> label) to pass to all_fair_values."""
    h = hist.copy()
    series = dict(SERIES)
    for col, (label, mk, yrs) in EXTRA.items():
        c = curves.get(mk)
        if c is not None and len(c) and yrs in c.columns:
            h[col] = c[yrs].reindex(h.index)
            series[col] = label
    if "BRENT" in h.columns and "GBPUSD" in h.columns:
        h["BRENT_GBP"] = h["BRENT"] / h["GBPUSD"]
    return h, series


def fair_value(hist: pd.DataFrame, target: str = "US_BE_10Y", window: int = 504, use_usd: bool = True,
               label: str | None = None) -> dict:
    """Fit the target breakeven (in %, from the desk's history) on ln(Brent) [and ln(USD broad)]
    over the last `window` days. Returns the fit, today's residual in bp, its z-score, the oil beta
    and the R², plus the fitted series for a chart. UK targets use Brent in sterling and no dollar."""
    oil = OIL.get(target.split("_")[0], "BRENT")
    cols = [target, oil] + (["USD_BROAD"] if use_usd and oil == "BRENT" and "USD_BROAD" in hist.columns else [])
    if any(c not in hist.columns for c in cols[:2]):
        return {"error": f"Need {target} and {oil} in the history."}
    # the target sets the days (no breakeven is carried forward); slow drivers are filled a few days
    d = hist[cols].copy()
    d[cols[1:]] = d[cols[1:]].ffill(limit=7)
    d = d.dropna().tail(window)
    if len(d) < 60:
        return {"error": "Not enough overlapping history."}
    y = d[target].to_numpy() * 100.0
    X = np.log(d[cols[1:]].to_numpy())
    coef, fit, r2 = _ols(y, X)
    if len(cols) == 3:  # keep the dollar only if it adds something
        coef1, fit1, r21 = _ols(y, X[:, :1])
        if r2 - r21 < 0.02:
            coef, fit, r2, cols = coef1, fit1, r21, cols[:2]
    res = y - fit
    sd = float(res.std())
    out = pd.DataFrame({"Actual": y, "Fair": fit, "Residual": res}, index=d.index)
    ok = bool(r2 >= MIN_R2)
    return {"target": target, "label": label or SERIES.get(target) or EXTRA.get(target, (target,))[0],
            "asof": str(d.index[-1].date()),
            "signal": ok, "note": "" if ok else f"Oil explains only {r2:.0%} of the moves over the window, so the "
                                                 "residual is not a signal.",
            "actual_bp": float(y[-1]), "fair_bp": float(fit[-1]), "residual_bp": float(res[-1]),
            "z": float(res[-1] / sd) if sd > 0 else np.nan, "r2": r2,
            "oil_beta_bp_per_10pct": float(coef[1] * np.log(1.1)),
            "usd_beta_bp_per_10pct": float(coef[2] * np.log(1.1)) if len(coef) > 2 else None,
            "drivers": cols[1:], "window_days": len(d), "series": out}


def all_fair_values(hist: pd.DataFrame, window: int = 504, series: dict | None = None) -> pd.DataFrame:
    rows = []
    for t, lab in (series or SERIES).items():
        r = fair_value(hist, t, window, label=lab)
        if "error" not in r:
            rows.append({k: r[k] for k in ("label", "asof", "actual_bp", "fair_bp", "residual_bp", "z", "r2", "signal",
                                            "oil_beta_bp_per_10pct", "usd_beta_bp_per_10pct", "drivers")})
    return pd.DataFrame(rows)
