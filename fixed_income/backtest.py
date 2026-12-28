"""The arithmetic behind the Backtester page: the level a trade is marked on, its carry, and its yearly rate.

Units. Curves are quoted long less short and flies twice the belly less the wings, in yield, with every leg
matched on DV01. A basis point on the level is a basis point on the long leg's DV01 for a curve and on one
wing's DV01 for a fly. The notional ratio sets the size of each leg. It never multiplies a yield: DV01-matched
legs make or lose the same per basis point whatever their notionals.
"""

from __future__ import annotations

import pandas as pd

from fixed_income.carry_rolldown import forward_carry_rolldown

CURVE = ["6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"]
YEAR = 365.25


def weekdays(df: pd.DataFrame) -> pd.DataFrame:
    """The master has a row for every calendar day, weekends filled forward. Those are not trading days."""
    return df[df.index.dayofweek < 5]


def trade_level(df: pd.DataFrame, trade_type: str, tenors: list[str]) -> pd.Series:
    """The yield (outright), spread (curve: [short, long]) or fly ([wing, belly, wing]), in percent."""
    sub = df[tenors].dropna()
    if trade_type == "Outright":
        return sub[tenors[0]]
    if trade_type == "Curve":
        return sub[tenors[1]] - sub[tenors[0]]
    return 2.0 * sub[tenors[1]] - sub[tenors[0]] - sub[tenors[2]]


def carry_rate(row: pd.Series, trade_type: str, tenors: list[str]) -> float:
    """Carry and roll of the receiver in bp a year, from that day's whole curve: the one-year forward less spot.
    It needs the points around each leg. With only the trade's own tenors the curve is flat and carry is nil."""
    curve = {t: float(row[t]) for t in CURVE if t in row.index and pd.notna(row[t])}
    if any(t not in curve for t in tenors):
        return float("nan")
    if trade_type == "Outright":
        args = ("outright", tenors[0])
    elif trade_type == "Curve":
        args = ("spread", tenors[1], tenors[0])
    else:
        args = ("fly", *tenors)
    return float(forward_carry_rolldown(curve, 0.0, *args, holding_months=12.0)["total"])


def carry_path(df: pd.DataFrame, index: pd.Index, trade_type: str, tenors: list[str], receive: bool):
    """(bp earned each day, bp a year on each day). A day earns the previous close's rate for the calendar days
    since it, so a Monday earns three."""
    have = [t for t in CURVE if t in df.columns]
    rate = df.loc[index, have].apply(carry_rate, axis=1, args=(trade_type, tenors)).ffill().fillna(0.0)
    rate = rate if receive else -rate
    gap = pd.Series(index, index=index).diff().dt.days.fillna(0.0)
    return rate.shift(1).fillna(0.0) * gap / YEAR, rate


def years(index: pd.Index) -> float:
    return max((index[-1] - index[0]).days, 1) / YEAR
