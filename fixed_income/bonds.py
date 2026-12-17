"""Bond maths for Treasury notes and bonds, and a fitted curve to judge each bond against.

  accrued, dirty, ytm      street-convention price and yield (semi-annual, actual/actual)
  zero_curve               a cubic-spline zero curve, fitted to every note and bond's price
  rich_cheap               each bond's yield less the yield the fitted curve gives it, in bp

A positive spread is cheap (the bond yields more than the curve says it should), negative is rich. On-the-run
issues are left out of the fit, because their liquidity premium is the thing being measured.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import brentq, least_squares


def _schedule(settle: pd.Timestamp, maturity: pd.Timestamp) -> list[pd.Timestamp]:
    """Coupon dates after settlement, last one being maturity, plus the one on or before settlement in front."""
    eom = maturity.is_month_end
    out, k = [maturity], 1
    while True:
        d = maturity - pd.DateOffset(months=6 * k)
        if eom:
            d = d + pd.offsets.MonthEnd(0)
        out.append(d)
        if d <= settle:
            break
        k += 1
    return out[::-1]


def cashflows(coupon: float, settle, maturity) -> tuple[np.ndarray, np.ndarray, float, float]:
    """(times in years from settlement, amounts per 100, accrued interest, fraction of the period left)."""
    settle, maturity = pd.Timestamp(settle), pd.Timestamp(maturity)
    sch = _schedule(settle, maturity)
    prev, nxt = sch[0], sch[1]
    w = (nxt - settle).days / max((nxt - prev).days, 1)
    acc = coupon / 2.0 * (1.0 - w)
    dates = sch[1:]
    amt = np.full(len(dates), coupon / 2.0)
    amt[-1] += 100.0
    t = np.array([(d - settle).days / 365.25 for d in dates])
    return t, amt, acc, w


def dirty_from_yield(y_pct: float, coupon: float, settle, maturity) -> float:
    _, amt, _, w = cashflows(coupon, settle, maturity)
    k = np.arange(len(amt)) + w
    return float(np.sum(amt / (1.0 + y_pct / 200.0) ** k))


def ytm(clean: float, coupon: float, settle, maturity) -> float:
    """Yield to maturity in %, street convention."""
    _, amt, acc, w = cashflows(coupon, settle, maturity)
    k = np.arange(len(amt)) + w
    target = clean + acc
    f = lambda y: float(np.sum(amt / (1.0 + y / 200.0) ** k)) - target  # noqa: E731
    try:
        return brentq(f, -5.0, 40.0, xtol=1e-9)
    except ValueError:
        return float("nan")


def risk(y_pct: float, coupon: float, settle, maturity) -> tuple[float, float]:
    """(modified duration, DV01 per 100 face) at a yield."""
    p0 = dirty_from_yield(y_pct, coupon, settle, maturity)
    up, dn = dirty_from_yield(y_pct + 0.01, coupon, settle, maturity), dirty_from_yield(y_pct - 0.01, coupon, settle, maturity)
    dv01 = (dn - up) / 2.0
    return dv01 / p0 * 100.0 * 100.0 / 100.0, dv01


KNOTS = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 25, 30.5])


def zero_curve(t: np.ndarray, values) -> np.ndarray:
    """Zero rate (continuously compounded, %) at maturities t: a natural cubic spline through one value a knot.
    Knots sit at the auction points, so the fit can bend where the market does (the 20-year sector, the
    seven-year) and nowhere else."""
    from scipy.interpolate import CubicSpline
    return CubicSpline(KNOTS, np.asarray(values, dtype=float), bc_type="natural")(np.clip(t, KNOTS[0], KNOTS[-1]))


def next_business_day(d: date) -> pd.Timestamp:
    return pd.Timestamp(d) + pd.tseries.offsets.BDay(1)


def rich_cheap(bonds: pd.DataFrame, day: date, min_years: float = 0.5) -> tuple[pd.DataFrame, dict]:
    """Fit the curve and score every bond.

    `bonds` needs cusip, coupon, maturity, price and (optionally) otr. Returns the bonds with years, yield,
    model yield, spread (bp, positive = cheap), duration and DV01, plus a dict describing the fit: parameters,
    how many bonds, and the root-mean-square error in bp."""
    settle = next_business_day(day)
    b = bonds.copy()
    b["years"] = (b["maturity"] - settle).dt.days / 365.25
    b = b[b["years"] >= min_years].reset_index(drop=True)
    if len(b) < 30:
        return pd.DataFrame(), {"error": "Too few priced bonds to fit a curve."}
    flows = [cashflows(c, settle, m) for c, m in zip(b["coupon"], b["maturity"])]
    b["accrued"] = [f[2] for f in flows]
    b["dirty"] = b["price"] + b["accrued"]
    b["yield"] = [ytm(p, c, settle, m) for p, c, m in zip(b["price"], b["coupon"], b["maturity"])]
    dur = np.array([risk(y, c, settle, m) for y, c, m in zip(b["yield"], b["coupon"], b["maturity"])])
    b["duration"], b["dv01"] = dur[:, 0], dur[:, 1]
    # one flat set of cash flows so the whole book prices in a single vector operation
    idx = np.concatenate([np.full(len(f[0]), i) for i, f in enumerate(flows)])
    T, A = np.concatenate([f[0] for f in flows]), np.concatenate([f[1] for f in flows])

    def model_dirty(p):
        pv = A * np.exp(-zero_curve(T, p) / 100.0 * T)
        return np.bincount(idx, weights=pv, minlength=len(b))

    use = ~b.get("otr", pd.Series(False, index=b.index)).fillna(False).to_numpy(dtype=bool)
    w = 1.0 / np.maximum(b["dv01"].to_numpy() * 100.0, 0.05)        # price error over DV01: an error in bp of yield

    def resid(p):
        fit_err = ((model_dirty(p) - b["dirty"].to_numpy()) * w)[use]
        rough = np.diff(p, 2) * 0.5                                  # a light penalty on kinks between knots
        return np.concatenate([fit_err, rough])

    order = b.sort_values("years")
    x0 = np.interp(KNOTS, order["years"].to_numpy(), order["yield"].to_numpy())
    sol = least_squares(resid, x0, loss="soft_l1", f_scale=3.0)
    md = model_dirty(sol.x)
    b["model_yield"] = [ytm(m - a, c, settle, mat) for m, a, c, mat in zip(md, b["accrued"], b["coupon"], b["maturity"])]
    b["spread_bp"] = (b["yield"] - b["model_yield"]) * 100.0
    rms = float(np.sqrt(np.mean(b.loc[use, "spread_bp"] ** 2)))
    return b, {"knots": KNOTS.tolist(), "zero": [round(float(v), 4) for v in sol.x], "bonds": int(use.sum()), "rms_bp": round(rms, 2),
               "settle": settle.date().isoformat(), "day": day.isoformat()}
