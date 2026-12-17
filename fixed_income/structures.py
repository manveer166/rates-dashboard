"""Rates structures by name: type "2s10s", "uk 2s5s10s", "sofr 5y", "10y swap spread" or "us 10y vs de 10y"
and get the level, its history and where it sits.

A structure is a market and a set of weighted tenors. Outrights are quoted in %, everything else in bp:

    curve   A/B        level = B - A                    (2s10s is the 10y less the 2y)
    fly     A/B/C      level = 2*B - A - C              (the belly against the wings, 1:2:1)
    spread  X vs Y     level = X - Y                    (swap spread = swap less government)

`parse` turns text into a Structure, `series` builds its history from the master frame (with the swap curves
joined in), `stats` summarises it, and `STANDARD` is the grid the desk monitor shows for each market.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TENOR_YEARS = {"1M": 1 / 12, "3M": 0.25, "6M": 0.5, "1Y": 1, "2Y": 2, "3Y": 3, "4Y": 4, "5Y": 5, "7Y": 7, "10Y": 10,
               "12Y": 12, "15Y": 15, "20Y": 20, "25Y": 25, "30Y": 30}

# market: (display name, column pattern, tenors it has, words that select it)
MARKETS = {
    "UST":     ("US Treasuries", "{}", ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"], ("us", "ust", "tsy", "treasury", "treasuries")),
    "SOFR":    ("SOFR swaps", "SOFR_{}", ["1Y", "2Y", "3Y", "4Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y"], ("sofr", "usd swap", "us swap", "swap")),
    "GILT":    ("Gilts", "UK_{}", ["2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"], ("uk", "gilt", "gilts", "gb")),
    "SONIA":   ("SONIA swaps", "SONIA_{}", ["1Y", "2Y", "3Y", "5Y", "10Y", "20Y", "30Y"], ("sonia", "gbp swap", "uk swap")),
    "BUND":    ("Bunds", "DE_{}", ["1Y", "2Y", "5Y", "10Y", "30Y"], ("de", "bund", "bunds", "german", "germany")),
    "EUAAA":   ("Euro AAA governments", "EU_{}", ["1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"], ("eu", "eur", "euro", "aaa")),
    "ESTR":    ("€STR swaps", "ESTR_{}", ["1Y", "2Y", "3Y", "5Y", "10Y", "30Y"], ("estr", "€str", "eur ois", "eur swap")),
    "EURIBOR": ("Euribor swaps", "EURIBOR_{}", ["2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y"], ("euribor",)),
    "JGB":     ("JGBs", "JP_{}", ["2Y", "5Y", "10Y", "30Y"], ("jp", "jgb", "jgbs", "japan")),
}
SWAP_OF = {"UST": "SOFR", "GILT": "SONIA", "BUND": "EURIBOR", "EUAAA": "ESTR"}


@dataclass
class Structure:
    label: str
    kind: str                                   # outright, curve, fly, spread
    legs: list = field(default_factory=list)    # (market, tenor, weight)
    unit: str = "bp"

    @property
    def columns(self) -> list[str]:
        return [MARKETS[m][1].format(t) for m, t, _ in self.legs]


def _tenor(tok: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2})\s*(y|yr|yrs|year|years|s|m|mo)?", tok.strip().lower())
    if not m:
        return None
    unit = "M" if (m.group(2) or "y") in ("m", "mo") else "Y"
    t = f"{int(m.group(1))}{unit}"
    return t if t in TENOR_YEARS else None


def _market(text: str, default: str = "UST") -> tuple[str, str]:
    """(market key, the text with the market words taken out). Longest name wins, so 'uk swap' is SONIA."""
    low = f" {text.lower()} "
    best = None
    for key, (_, _, _, words) in MARKETS.items():
        for w in words:
            if f" {w} " in low and (best is None or len(w) > len(best[1])):
                best = (key, w)
    if best is None:
        return default, text
    return best[0], low.replace(f" {best[1]} ", " ").strip()


def _one(text: str, default_market: str = "UST") -> Structure | None:
    market, rest = _market(text, default_market)
    rest = re.sub(r"\b(steepener|flattener|curve|fly|butterfly|outright|yield|rate)\b", " ", rest.lower())
    toks = [t for t in re.split(r"[\s/\-,]+", rest) if t]
    if len(toks) == 1 and re.fullmatch(r"(\d{1,2}s){2,3}", toks[0]):
        toks = re.findall(r"\d{1,2}s", toks[0])
    tenors = [_tenor(t) for t in toks]
    if not tenors or any(t is None for t in tenors) or len(tenors) > 3:
        return None
    name = MARKETS[market][0]
    if len(tenors) == 1:
        return Structure(f"{name} {tenors[0]}", "outright", [(market, tenors[0], 1.0)], unit="%")
    tenors = sorted(tenors, key=TENOR_YEARS.get)
    short = "".join(t.rstrip("YM") + "s" for t in tenors)
    if len(tenors) == 2:
        return Structure(f"{name} {short}", "curve", [(market, tenors[0], -1.0), (market, tenors[1], 1.0)])
    return Structure(f"{name} {short}", "fly", [(market, tenors[0], -1.0), (market, tenors[1], 2.0), (market, tenors[2], -1.0)])


def parse(text: str) -> Structure | None:
    """Text to a Structure, or None when it cannot be read."""
    t = " ".join(str(text).replace("€", "e").split()).strip()
    if not t:
        return None
    low = t.lower()
    m = re.search(r"\b(swap spread|ss|asw)\b", low)
    if m:
        gov = _one(low.replace(m.group(1), " "))
        if gov is None or gov.kind != "outright":
            return None
        gm, tenor, _ = gov.legs[0]
        sm = SWAP_OF.get(gm)
        if sm is None or tenor not in MARKETS[sm][2]:
            return None
        return Structure(f"{MARKETS[gm][0]} {tenor} swap spread ({MARKETS[sm][0].split()[0]})", "spread",
                         [(sm, tenor, 1.0), (gm, tenor, -1.0)])
    if re.search(r"\b(vs|versus|against|less|minus)\b", low):
        a, b = re.split(r"\b(?:vs|versus|against|less|minus)\b", low, maxsplit=1)
        left = _one(a)
        right = _one(b, left.legs[0][0]) if left is not None else None
        if left is None or right is None:
            return None
        legs = [(m_, t_, w) for m_, t_, w in left.legs] + [(m_, t_, -w) for m_, t_, w in right.legs]
        return Structure(f"{left.label} vs {right.label}", "spread", legs)
    return _one(t)


def frame(master: pd.DataFrame, swaps: pd.DataFrame | None = None) -> pd.DataFrame:
    """The master frame on business days only, with the traded swap curves joined on and thin swap days filled
    forward up to five days. The master carries weekend rows (some daily series print seven days a week), and
    a "one-day change" across a Sunday would be no change at all."""
    master = master[master.index.dayofweek < 5]
    if swaps is None or swaps.empty:
        return master
    extra = swaps.reindex(master.index.union(swaps.index)).ffill(limit=5).reindex(master.index)
    out = master.drop(columns=[c for c in extra.columns if c in master.columns])
    return out.join(extra)


def series(df: pd.DataFrame, s: Structure) -> pd.Series:
    """History of a structure: % for an outright, bp for the rest. Empty if a leg has no data."""
    cols = s.columns
    if any(c not in df.columns for c in cols):
        return pd.Series(dtype=float, name=s.label)
    x = sum(df[c] * w for c, (_, _, w) in zip(cols, s.legs))
    if s.unit == "bp":
        x = x * 100.0
    return x.dropna().rename(s.label)


def stats(x: pd.Series, unit: str = "bp") -> dict:
    """Level, changes over a day, week and month (always bp), z-scores, one-year percentile and daily vol."""
    if x is None or len(x) < 5:
        return {}
    k = 100.0 if unit == "%" else 1.0
    last = float(x.iloc[-1])
    chg = lambda n: float((last - x.iloc[-1 - n]) * k) if len(x) > n else np.nan  # noqa: E731
    w3, w1y = x.tail(63), x.tail(252)
    z = lambda w: float((last - w.mean()) / w.std()) if len(w) > 20 and w.std() > 0 else np.nan  # noqa: E731
    return {"level": last, "as_of": x.index[-1], "d1": chg(1), "w1": chg(5), "m1": chg(21), "z3m": z(w3), "z1y": z(w1y),
            "pct1y": float((w1y <= last).mean() * 100) if len(w1y) > 20 else np.nan,
            "vol": float(x.diff().tail(20).std() * k) if len(x) > 21 else np.nan,
            "hi1y": float(w1y.max()), "lo1y": float(w1y.min()), "mean1y": float(w1y.mean())}


def roll_3m(df: pd.DataFrame, s: Structure) -> float:
    """What the level does over three months if the curve stays where it is and every leg ages: in bp.
    Each leg rolls down its own curve, interpolated between quoted tenors."""
    total = 0.0
    for market, tenor, w in s.legs:
        pat, tenors = MARKETS[market][1], MARKETS[market][2]
        pts = [(TENOR_YEARS[t], df[pat.format(t)].dropna()) for t in tenors if pat.format(t) in df.columns]
        pts = [(yrs, float(v.iloc[-1])) for yrs, v in pts if len(v)]
        if len(pts) < 2:
            return float("nan")
        xs, ys = zip(*sorted(pts))
        T = TENOR_YEARS[tenor]
        if T - 0.25 < xs[0]:
            return float("nan")
        total += w * (np.interp(T - 0.25, xs, ys) - np.interp(T, xs, ys)) * 100.0
    return total


def dv01_weights(df: pd.DataFrame, s: Structure, notional_bp: float = 10_000.0) -> list[dict]:
    """Notional on each leg for `notional_bp` dollars a basis point on the structure: risk-weighted, so a curve
    is flat to a parallel move and a fly to a parallel move and (near enough) a steepening."""
    from fixed_income.risk import dv01_par
    out = []
    for (market, tenor, w), col in zip(s.legs, s.columns):
        if col not in df.columns or df[col].dropna().empty:
            return []
        y = float(df[col].dropna().iloc[-1])
        per_mm = dv01_par(TENOR_YEARS[tenor], y)            # dollars a bp on 1mm
        # a fly carries the full risk in the belly and half in each wing; a curve or spread the full risk each side
        risk = notional_bp / 2.0 if (s.kind == "fly" and abs(w) == 1) else notional_bp
        out.append({"Leg": f"{MARKETS[market][0]} {tenor}", "Side": "Pay / short" if w > 0 else "Receive / long",
                    "Yield": round(y, 3), "DV01 ($/bp)": round(risk), "Notional ($mm)": round(risk / per_mm, 1)})
    return out


STANDARD = {
    "UST":   ["2y", "5y", "10y", "30y", "2s5s", "2s10s", "5s10s", "5s30s", "10s30s", "2s5s10s", "5s10s30s", "2s10s30s"],
    "SOFR":  ["2y", "5y", "10y", "30y", "2s5s", "2s10s", "5s10s", "5s30s", "10s30s", "2s5s10s", "5s10s30s"],
    "GILT":  ["2y", "5y", "10y", "30y", "2s5s", "2s10s", "5s10s", "10s30s", "2s5s10s", "5s10s30s"],
    "SONIA": ["2y", "5y", "10y", "30y", "2s5s", "2s10s", "5s10s", "10s30s", "2s5s10s"],
    "BUND":  ["2y", "5y", "10y", "30y", "2s5s", "2s10s", "5s10s", "10s30s", "2s5s10s"],
    "ESTR":  ["2y", "5y", "10y", "2s5s", "2s10s", "5s10s", "2s5s10s"],
    "JGB":   ["2y", "5y", "10y", "30y", "2s10s", "10s30s"],
}
SPREADS = ["us 2y swap spread", "us 5y swap spread", "us 10y swap spread", "us 30y swap spread",
           "uk 10y swap spread", "uk 30y swap spread", "de 10y swap spread",
           "us 10y vs de 10y", "us 10y vs uk 10y", "uk 10y vs de 10y", "us 2y vs de 2y", "uk 2y vs de 2y", "us 10y vs jp 10y"]


def grid(df: pd.DataFrame, market: str | None = None, names: list[str] | None = None) -> pd.DataFrame:
    """The monitor table: one row a structure with level, changes, z-scores, percentile, vol and roll."""
    words = MARKETS[market][3][0] if market else ""
    rows = []
    for n in (names or STANDARD[market]):
        s = parse(f"{words} {n}".strip())
        if s is None:
            continue
        st = stats(series(df, s), s.unit)
        if not st:
            continue
        rows.append({"Structure": s.label if not market else n, "Kind": s.kind, "Level": st["level"], "Unit": s.unit,
                     "1d (bp)": st["d1"], "1w (bp)": st["w1"], "1m (bp)": st["m1"], "z 3m": st["z3m"], "z 1y": st["z1y"],
                     "1y %ile": st["pct1y"], "Vol (bp/day)": st["vol"], "3m roll (bp)": roll_3m(df, s),
                     "As of": st["as_of"].strftime("%d %b")})
    return pd.DataFrame(rows)
