"""Traded swap rates from DTCC's public swap data repository (SDR).

Every swap a US-regulated dealer trades is reported to a repository and published, without names, the same
day. DTCC publishes each day's rates trades as one file. This module turns a day's file into:

  * a closing swap curve for USD SOFR, EUR €STR, GBP SONIA (all OIS) and EUR Euribor, at standard tenors
  * the meeting-dated OIS that traded: forward-starting swaps that run from one central bank date to the
    next, which is the market's own price for the policy rate after each meeting

No vendor is involved: these are executed trades, not quotes. The limits are the ones that follow from that.
A tenor only has a level on a day it traded at least three times, the "close" is the median of the trades in
the last three hours of the local session (not an official fixing), and packages (curves, flies, swap
spreads) are left out because their legs are reported at off-market rates.

    update_store(days)     download any missing days and rewrite data/store/sdr_*.csv
    load_curve()           the stored closing curve: one row a day, columns like SOFR_10Y, ESTR_2Y, SONIA_5Y
    load_meetings()        the stored meeting-dated trades: day, index, start, end, rate, trades
    SDRFetcher             the curve as a pipeline fetcher (tops up the last few days if the store is behind)
"""

from __future__ import annotations

import io
import logging
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from data.fetchers.base import BaseFetcher, get_session

logger = logging.getLogger(__name__)

URL = "https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/CFTC_CUMULATIVE_RATES_{:%Y_%m_%d}.zip"
STORE = Path(__file__).parent.parent / "store"
CURVE_CSV, COUNT_CSV, MEET_CSV = STORE / "sdr_curve.csv", STORE / "sdr_counts.csv", STORE / "sdr_meetings.csv"

# index -> (how the underlier is named in the file, product, close window in UTC hours)
INDICES = {
    "SOFR":    ("USD-SOFR", "Swap OIS USD", (19, 22)),
    "ESTR":    ("EuroSTR", "Swap OIS EUR", (14, 17)),
    "SONIA":   ("SONIA", "Swap OIS GBP", (14, 17)),
    "EURIBOR": ("EUR-EURIBOR", "Swap Fxd Flt EUR", (14, 17)),
}
TENORS = {"1M": 1 / 12, "3M": 0.25, "6M": 0.5, "1Y": 1, "2Y": 2, "3Y": 3, "4Y": 4, "5Y": 5, "7Y": 7, "10Y": 10,
          "12Y": 12, "15Y": 15, "20Y": 20, "25Y": 25, "30Y": 30}
EURIBOR_FROM = 2          # Euribor swaps under 2y are quoted against a different fixing: left out
MIN_TRADES = 3
BAND_PCT = 0.25           # a trade more than 25bp from the tenor's median that day is an off-market coupon
KEEP = ["index", "exec", "start", "end", "rate", "notional", "package"]


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False),
                         errors="coerce")


def parse(raw: pd.DataFrame) -> pd.DataFrame:
    """The trades worth keeping from one day's file: new, outright-or-package vanilla fixed-float swaps in the
    four indices, with a fixed rate and no upfront payment. Rates in %."""
    d = raw[(raw["Action type"] == "NEWT") & (raw["Event type"] == "TRAD")]
    under, fisn = d["UPI Underlier Name"].astype(str), d["UPI FISN"].astype(str)
    idx = pd.Series(None, index=d.index, dtype=object)
    for name, (u, prod, _) in INDICES.items():
        idx[under.str.contains(u, regex=False) & fisn.str.contains(prod, regex=False)] = name
    d = d[idx.notna()].copy()
    d["index"] = idx[idx.notna()]
    fix = _num(d["Fixed rate-Leg 1"]).fillna(_num(d["Fixed rate-Leg 2"]))
    d["rate"] = fix * 100.0
    for col, src in (("exec", "Execution Timestamp"), ("start", "Effective Date"), ("end", "Expiration Date")):
        d[col] = pd.to_datetime(d[src], errors="coerce", utc=True).dt.tz_localize(None)
    d["notional"] = _num(d["Notional amount-Leg 1"])
    d["package"] = d["Package indicator"].astype(str).str.lower().eq("true")
    clean = d["rate"].between(-2, 20) & d["exec"].notna() & d["start"].notna() & d["end"].notna()
    if "Other payment amount" in d:
        clean &= _num(d["Other payment amount"]).fillna(0).abs() < 1
    for col in ("Option Type", "Embedded Option type"):
        if col in d:
            clean &= d[col].isna()
    return d.loc[clean, KEEP].reset_index(drop=True)


def fetch_day(day: date, sess=None, timeout: int = 60) -> pd.DataFrame | None:
    """One day's cleaned trades, or None when DTCC has no file for it (weekend, holiday, not out yet)."""
    sess = sess or get_session()
    r = sess.get(URL.format(day), timeout=timeout)
    if r.status_code != 200 or r.content[:2] != b"PK":
        return None
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return parse(pd.read_csv(z.open(z.namelist()[0]), low_memory=False))


def _close(t: pd.DataFrame, window: tuple[int, int]) -> tuple[float, int]:
    """Closing level of one tenor: trades within 25bp of the day's median, then the median of those in the
    close window, or of the last five before it ends when the window is thin."""
    med = t["rate"].median()
    t = t[(t["rate"] - med).abs() <= BAND_PCT].sort_values("exec")
    if len(t) < MIN_TRADES:
        return np.nan, len(t)
    h = t["exec"].dt.hour
    late = t[(h >= window[0]) & (h < window[1])]
    if len(late) >= MIN_TRADES:
        return float(late["rate"].median()), len(t)
    before = t[h < window[1]]
    return float((before if len(before) >= MIN_TRADES else t)["rate"].tail(5).median()), len(t)


def curve(trades: pd.DataFrame) -> tuple[dict, dict]:
    """({series: closing rate}, {series: trades}) for one day, from spot-starting outright swaps."""
    t = trades[~trades["package"]].copy()
    t["lead"] = (t["start"].dt.normalize() - t["exec"].dt.normalize()).dt.days
    t["days"] = (t["end"] - t["start"]).dt.days
    spot = t[t["lead"].between(0, 5)]
    levels, counts = {}, {}
    for name, (_, _, window) in INDICES.items():
        x = spot[spot["index"] == name]
        for lab, yrs in TENORS.items():
            if name == "EURIBOR" and yrs < EURIBOR_FROM:
                continue
            leg = x[(x["days"] - yrs * 365.25).abs() <= max(4.0, yrs * 2)]
            if leg.empty:
                continue
            lvl, n = _close(leg, window)
            counts[f"{name}_{lab}"] = n
            if np.isfinite(lvl):
                levels[f"{name}_{lab}"] = round(lvl, 4)
    return levels, counts


def meeting_dated(trades: pd.DataFrame, day: date) -> pd.DataFrame:
    """Forward-starting OIS of under three months that traded at least twice: start, end, median rate, trades.
    Dealers trade these from one policy meeting's effective date to the next, so each is the overnight rate
    priced for the stretch after a meeting."""
    t = trades[(trades["index"] != "EURIBOR")].copy()
    t["lead"] = (t["start"].dt.normalize() - pd.Timestamp(day)).dt.days
    t["days"] = (t["end"] - t["start"]).dt.days
    t = t[(t["lead"] > 2) & (t["lead"] < 560) & t["days"].between(20, 80)]
    if t.empty:
        return pd.DataFrame(columns=["day", "index", "start", "end", "rate", "trades", "notional"])
    med = t.groupby(["index", "start", "end"])["rate"].transform("median")
    t = t[(t["rate"] - med).abs() <= BAND_PCT]
    g = t.groupby(["index", "start", "end"]).agg(rate=("rate", "median"), trades=("rate", "size"),
                                                 notional=("notional", "sum")).reset_index()
    g = g[g["trades"] >= 2]
    g.insert(0, "day", pd.Timestamp(day))
    g["rate"] = g["rate"].round(4)
    return g


def load_curve() -> pd.DataFrame:
    if not CURVE_CSV.exists():
        return pd.DataFrame()
    return pd.read_csv(CURVE_CSV, index_col=0, parse_dates=True).sort_index()


def load_counts() -> pd.DataFrame:
    if not COUNT_CSV.exists():
        return pd.DataFrame()
    return pd.read_csv(COUNT_CSV, index_col=0, parse_dates=True).sort_index()


def load_meetings() -> pd.DataFrame:
    if not MEET_CSV.exists():
        return pd.DataFrame(columns=["day", "index", "start", "end", "rate", "trades", "notional"])
    return pd.read_csv(MEET_CSV, parse_dates=["day", "start", "end"])


def update_store(days: int = 7, end: date | None = None, sess=None, log=None) -> dict:
    """Fetch every business day in the last `days` that the store does not hold yet and rewrite the CSVs.
    Returns {"added": [...], "missing": [...]}; a day DTCC has not published is simply tried again next time."""
    STORE.mkdir(exist_ok=True)
    end = end or date.today()
    cur, cnt, meet = load_curve(), load_counts(), load_meetings()
    have = set(cur.index.date) if not cur.empty else set()
    want = [d.date() for d in pd.bdate_range(end - timedelta(days=days), end) if d.date() not in have]
    sess = sess or get_session()
    added, missing, new_c, new_n, new_m = [], [], {}, {}, []
    for day in want:
        try:
            tr = fetch_day(day, sess)
        except Exception as e:  # noqa: BLE001
            logger.warning("SDR %s failed: %s", day, e)
            tr = None
        if tr is None or tr.empty:
            missing.append(str(day))
            continue
        lv, n = curve(tr)
        if not lv:
            missing.append(str(day))
            continue
        new_c[pd.Timestamp(day)], new_n[pd.Timestamp(day)] = lv, n
        new_m.append(meeting_dated(tr, day))
        added.append(str(day))
        if log:
            log(f"{day}: {len(lv)} levels, {len(new_m[-1])} meeting-dated")
    if added:
        cur = pd.concat([cur, pd.DataFrame.from_dict(new_c, orient="index")]).sort_index()
        cnt = pd.concat([cnt, pd.DataFrame.from_dict(new_n, orient="index")]).sort_index()
        order = [f"{i}_{t}" for i in INDICES for t in TENORS]
        cur = cur[[c for c in order if c in cur.columns]]
        cnt = cnt[[c for c in order if c in cnt.columns]]
        meet = pd.concat([meet] + new_m, ignore_index=True).sort_values(["day", "index", "start"])
        cur.to_csv(CURVE_CSV, float_format="%.4f")
        cnt.to_csv(COUNT_CSV, float_format="%.0f")
        meet.to_csv(MEET_CSV, index=False, date_format="%Y-%m-%d")
    return {"added": added, "missing": missing}


def despike(cur: pd.DataFrame, max_gap_bp: float = 20.0) -> pd.DataFrame:
    """Blank a level that sits more than `max_gap_bp` from the median of the five days around it. A real move
    shifts the median with it; a day built from a few off-market trades stands alone. The newest two days
    have no days after them to compare with, so they are only blanked on a gap of twice that."""
    out = cur.copy()
    for c in out.columns:
        s = out[c].dropna()
        if len(s) < 5:
            continue
        gap = (s - s.rolling(5, center=True, min_periods=3).median()).abs() * 100
        bad = gap > max_gap_bp
        tail = s.index[-2:]
        trail = (s - s.shift(1).rolling(4, min_periods=2).median()).abs() * 100
        bad.loc[tail] = trail.loc[tail] > 2 * max_gap_bp
        out.loc[bad[bad].index, c] = np.nan
    return out


def gap_days(cur: pd.DataFrame, cap: int = 45) -> int:
    """How far back a top-up has to look: from the last stored day, plus a few, up to `cap` (about 30 files)."""
    if cur.empty:
        return 30
    return int(min(cap, max(5, (pd.Timestamp.today().normalize() - cur.index.max()).days + 3)))


class SDRFetcher(BaseFetcher):
    """The stored traded-swap curve, topped up with the last few days when the store is behind."""

    def fetch(self) -> pd.DataFrame:
        cur = load_curve()
        last = cur.index.max().date() if not cur.empty else None
        target = (pd.Timestamp(self.end) - pd.tseries.offsets.BDay(1)).date()
        if not self.use_cache or last is None or last < target:
            try:
                update_store(days=gap_days(cur), end=pd.Timestamp(self.end).date(), sess=self.session)
                cur = load_curve()
            except Exception as e:  # noqa: BLE001
                logger.warning("SDR top-up failed, serving the stored curve: %s", e)
        if cur.empty:
            return cur
        cur = despike(cur)
        return cur.loc[self.start:self.end]


if __name__ == "__main__":
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    print(update_store(days=n, log=print))
