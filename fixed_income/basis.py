"""Treasury futures against the bonds that can be delivered into them.

For each contract: the deliverable basket, each bond's conversion factor (CME's formula), gross basis, carry
to the last delivery day, net basis and implied repo. The cheapest to deliver is the bond with the highest
implied repo. From it come the contract's forward yield and DV01, which is what a hedge ratio needs.

Financing is at one flat rate (SOFR by default): there is no term repo curve in public data, so net basis
and implied repo are indicative to a few ticks of a 32nd, and the delivery options are not valued.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date

import numpy as np
import pandas as pd

from fixed_income import bonds as B

# contract: (name, remaining maturity window in years at the first delivery day, original term cap in years,
#            how the remaining term is rounded for the conversion factor)
CONTRACTS = {
    "ZT": ("2Y Note", (1.75, 2.0), 5.25, "month"),
    "ZF": ("5Y Note", (4.1667, 5.25), 5.25, "month"),
    "ZN": ("10Y Note", (6.5, 8.0), 10.0, "quarter"),
    "TN": ("Ultra 10Y", (9.4167, 10.0), 10.0, "quarter"),
    "ZB": ("30Y Bond", (15.0, 25.0), 31.0, "quarter"),
    "UB": ("Ultra Bond", (25.0, 31.0), 31.0, "quarter"),
}
MONTH_CODE = {3: "H", 6: "M", 9: "U", 12: "Z"}
FACE = {"ZT": 200_000}          # every other contract is $100,000 face


def front_month(asof: date) -> tuple[int, int]:
    """The nearest quarterly contract not yet in its delivery month (the one the market trades)."""
    y, m = asof.year, asof.month
    while True:
        m += 1
        if m > 12:
            y, m = y + 1, 1
        if m in MONTH_CODE:
            return y, m


def symbol(root: str, year: int, month: int) -> str:
    return f"{root}{MONTH_CODE[month]}{year % 100:02d}.CBT"


def _months_between(a: pd.Timestamp, b: pd.Timestamp) -> int:
    n = (b.year - a.year) * 12 + (b.month - a.month)
    return n - (1 if b.day < a.day else 0)


def conversion_factor(coupon_pct: float, maturity, first_delivery, rounding: str) -> float:
    """CME conversion factor: the price at which the bond yields 6%, with its remaining term rounded down to
    a whole quarter (10Y, Ultra 10Y, bond, Ultra bond) or a whole month (2Y, 5Y)."""
    months = _months_between(pd.Timestamp(first_delivery), pd.Timestamp(maturity))
    n, z = divmod(months, 12)
    if rounding == "quarter":
        z = z - z % 3
    c = coupon_pct / 100.0
    v = z if z < 7 else (3 if rounding == "quarter" else z - 6)
    a = 1.0 / 1.03 ** (v / 6.0)
    b = (c / 2.0) * (6 - v) / 6.0
    cc = 1.0 / 1.03 ** (2 * n if z < 7 else 2 * n + 1)
    d = (c / 0.06) * (1.0 - cc)
    return round(a * (c / 2.0 + cc + d) - b, 4)


def last_delivery(root: str, year: int, month: int) -> pd.Timestamp:
    eom = pd.Timestamp(year, month, monthrange(year, month)[1])
    last_bd = eom if eom.dayofweek < 5 else eom - pd.tseries.offsets.BDay(1)
    return last_bd + pd.tseries.offsets.BDay(3) if root in ("ZT", "ZF") else last_bd


def basket(root: str, bonds: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
    name, (lo, hi), cap, rounding = CONTRACTS[root]
    first = pd.Timestamp(year, month, 1)
    rem = np.array([_months_between(first, m) / 12.0 for m in bonds["maturity"]])
    ok = (rem >= lo - 1e-9) & (rem <= hi + 1e-9)
    b = bonds[ok].copy()
    if root in ("ZT", "ZF", "ZN", "TN") and "original_years" in b:
        b = b[b["original_years"].fillna(cap) <= cap]
    if root == "TN" and "original_years" in b:
        b = b[b["original_years"].fillna(10) == 10]
    b["cf"] = [conversion_factor(c, m, first, rounding) for c, m in zip(b["coupon"], b["maturity"])]
    return b


def analyse(root: str, bonds: pd.DataFrame, futures_price: float, day: date, repo_pct: float,
            year: int | None = None, month: int | None = None) -> tuple[pd.DataFrame, dict]:
    """The basket for one contract with basis numbers, cheapest to deliver first, and a summary dict."""
    if year is None:
        year, month = front_month(day)
    b = basket(root, bonds, year, month)
    if b.empty or not np.isfinite(futures_price):
        return pd.DataFrame(), {"error": "No deliverable bonds priced."}
    settle = B.next_business_day(day)
    deliver = last_delivery(root, year, month)
    days = (deliver - settle).days
    rows = []
    for _, r in b.iterrows():
        t, amt, acc, _ = B.cashflows(r["coupon"], settle, r["maturity"])
        _, _, acc_d, _ = B.cashflows(r["coupon"], deliver, r["maturity"])
        sch = B._schedule(settle, r["maturity"])
        interim = [(d, r["coupon"] / 2.0) for d in sch[1:] if settle < d <= deliver]
        cpn = sum(c for _, c in interim)
        dirty = r["price"] + acc
        gross = r["price"] - r["cf"] * futures_price
        coupon_income = (acc_d + cpn) - acc
        financing = dirty * repo_pct / 100.0 * days / 360.0
        carry = coupon_income - financing
        invoice = r["cf"] * futures_price + acc_d
        reinvest = sum(c * repo_pct / 100.0 * (deliver - d).days / 360.0 for d, c in interim)
        irr = ((invoice + cpn + reinvest) / dirty - 1.0) * 360.0 / max(days, 1) * 100.0
        y = B.ytm(r["price"], r["coupon"], settle, r["maturity"])
        fwd_clean = r["cf"] * futures_price
        fwd_y = B.ytm(fwd_clean, r["coupon"], deliver, r["maturity"])
        _, dv01_fwd = B.risk(fwd_y, r["coupon"], deliver, r["maturity"])
        rows.append({"CUSIP": r["cusip"], "Coupon": r["coupon"], "Maturity": r["maturity"], "Price": r["price"],
                     "Yield": y, "CF": r["cf"], "Gross basis (32nds)": gross * 32, "Carry (32nds)": carry * 32,
                     "Net basis (32nds)": (gross - carry) * 32, "Implied repo (%)": irr,
                     "Forward yield": fwd_y, "DV01 ($ a contract)": dv01_fwd / r["cf"] * FACE.get(root, 100_000) / 100.0})
    out = pd.DataFrame(rows).sort_values("Implied repo (%)", ascending=False).reset_index(drop=True)
    ctd = out.iloc[0]
    runner = out.iloc[1] if len(out) > 1 else None
    return out, {"contract": f"{root}{MONTH_CODE[month]}{year % 100:02d}", "name": CONTRACTS[root][0], "futures": futures_price,
                 "ctd": f"{ctd['Coupon']:.3f}% {ctd['Maturity']:%b %Y}", "ctd_cusip": ctd["CUSIP"],
                 "implied_repo": float(ctd["Implied repo (%)"]), "net_basis": float(ctd["Net basis (32nds)"]),
                 "forward_yield": float(ctd["Forward yield"]), "dv01": float(ctd["DV01 ($ a contract)"]),
                 "switch_cushion_bp": (float(ctd["Implied repo (%)"] - runner["Implied repo (%)"]) * 100 if runner is not None else None),
                 "delivery": deliver.date().isoformat(), "days": days, "repo": repo_pct, "basket": len(out)}
