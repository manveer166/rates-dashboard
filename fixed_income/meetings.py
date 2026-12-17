"""What the market prices for each central bank meeting.

Three ways in, best first:

  traded      Meeting-dated OIS from the swap repository (data/fetchers/sdr.py): a swap that starts on the day
              a decision takes effect and ends on the next one. Its rate is the overnight rate the market
              expects between the two, with nothing to fit or assume. This is how dealers quote the path.
  futures     Fed funds futures (Fed only). Each contract settles on the month's average effective rate, so a
              month with a meeting is a weighted average of the rate before and after it.
  fitted      The Bank of England's fitted SONIA curve (BoE only), assuming the rate steps only at meetings.
              Used for MPC dates where no meeting-dated swap traded.

Every path is a list of steps: meeting date, the overnight rate priced after it, the change at that meeting
in bp, and that change as a share of a 25bp move. "Share of a move" above 100% means more than 25bp is priced.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

import numpy as np
import pandas as pd

# Decision dates from the banks' own calendars (checked December 2026). FOMC dates for 2027 are tentative
# until the Fed confirms them. Add dates here as the banks publish them.
MEETINGS = {
    "Fed": ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27",
            "2027-12-08"],
    "BoE": ["2026-12-17", "2027-02-04", "2027-03-18", "2027-04-29", "2027-06-17", "2027-07-29", "2027-09-16",
            "2027-11-04", "2027-12-16"],
    "ECB": ["2026-12-17", "2027-02-04", "2027-03-18", "2027-04-29", "2027-06-10", "2027-07-22", "2027-09-09",
            "2027-10-28", "2027-12-16"],
}
SPEC = {
    # bank: swap index, overnight column, policy column, days from decision to the rate taking effect (lo, hi)
    "Fed": {"index": "SOFR", "overnight": "SOFR", "policy": None, "effective": (0, 3), "name": "SOFR"},
    "BoE": {"index": "SONIA", "overnight": "UK_SONIA", "policy": "UK_BANK_RATE", "effective": (0, 2), "name": "SONIA"},
    "ECB": {"index": "ESTR", "overnight": "EU_ESTR", "policy": "ECB_RATE", "effective": (4, 9), "name": "€STR"},
}
STEP = 25.0


def upcoming(bank: str, asof: date) -> list[date]:
    return [d for d in (date.fromisoformat(x) for x in MEETINGS[bank]) if d >= asof]


def _steps(bank: str, asof: date, start_rate: float, post: dict[date, tuple[float, str]]) -> pd.DataFrame:
    """Rows for every upcoming meeting with a priced post-meeting rate, chained from today's overnight rate."""
    rows, prev = [], start_rate
    for m in upcoming(bank, asof):
        if m not in post:
            continue
        rate, src = post[m]
        chg = (rate - prev) * 100
        rows.append({"Meeting": pd.Timestamp(m), "Rate after": round(rate, 3), "Move (bp)": round(chg, 1),
                     "Share of 25bp": round(chg / STEP * 100), "Total (bp)": round((rate - start_rate) * 100, 1),
                     "Source": src})
        prev = rate
    return pd.DataFrame(rows)


def from_traded(bank: str, meet: pd.DataFrame, asof: date, overnight: float, max_age_days: int = 4) -> pd.DataFrame:
    """Path from meeting-dated OIS. `meet` is data.fetchers.sdr.load_meetings(). For each meeting the latest
    trade day within `max_age_days` is used, and the source column says which day and how many trades."""
    spec = SPEC[bank]
    m = meet[(meet["index"] == spec["index"]) & (meet["day"] <= pd.Timestamp(asof))
             & (meet["day"] >= pd.Timestamp(asof) - pd.Timedelta(days=max_age_days + 2))]
    if m.empty:
        return pd.DataFrame()
    dates = upcoming(bank, asof - timedelta(days=1))
    post = {}
    lo, hi = spec["effective"]
    for i, d in enumerate(dates):
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        lead = (m["start"] - pd.Timestamp(d)).dt.days
        c = m[lead.between(lo, hi)]
        if nxt is not None:
            # must end at the next meeting's effective date, give or take: a swap spanning two meetings is not a step
            c = c[((c["end"] - pd.Timestamp(nxt)).dt.days).between(lo - 1, hi + 1)]
        if c.empty:
            continue
        last_day = c["day"].max()
        c = c[c["day"] == last_day].sort_values("trades").iloc[-1]
        post[d] = (float(c["rate"]), f"traded {last_day:%d %b}, {int(c['trades'])} trades")
    return _steps(bank, asof, overnight, post)


def from_fed_funds(strip: pd.DataFrame, asof: date, effr: float, col: str = "rate") -> pd.DataFrame:
    """Path from fed funds futures. `strip` is data.fetchers.market.fed_funds_strip(): one row a contract month
    with the implied average rate. A month with no meeting gives the rate outright; a month with one is solved
    for the rate after it, unless the month after has no meeting, in which case that month is the answer."""
    if strip is None or strip.empty or col not in strip:
        return pd.DataFrame()
    avg = {(r["month"].year, r["month"].month): float(r[col]) for _, r in strip.iterrows() if pd.notna(r[col])}
    dates = upcoming("Fed", asof)
    has_meeting = {(d.year, d.month) for d in (date.fromisoformat(x) for x in MEETINGS["Fed"])}
    post, prev = {}, effr
    for d in dates:
        ym = (d.year, d.month)
        nxt = (d.year + (d.month == 12), d.month % 12 + 1)
        before = (d.year - (d.month == 1), (d.month - 2) % 12 + 1)
        if before in avg and before not in has_meeting and before >= (asof.year, asof.month):
            prev = avg[before]
        if nxt in avg and nxt not in has_meeting:
            rate = avg[nxt]
        elif ym in avg:
            n = monthrange(*ym)[1]
            after = n - d.day            # the new rate applies from the day after the decision
            if after < 3:
                continue
            rate = (avg[ym] * n - prev * d.day) / after
        else:
            continue
        post[d] = (rate, "fed funds futures")
        prev = rate
    return _steps("Fed", asof, effr, post)


def from_fitted(bank: str, nodes: pd.Series, asof: date, overnight: float) -> pd.DataFrame:
    """Path from a fitted OIS zero curve. `nodes` maps maturity in months to a continuously compounded rate
    in %. The overnight rate is taken to sit at today's fixing until the first meeting and to step only at
    meetings; each step is the forward rate between two meeting dates."""
    nodes = nodes.dropna()
    if nodes.empty:
        return pd.DataFrame()
    t = np.r_[0.0, np.array([float(m) for m in nodes.index]) / 12.0]
    zt = np.r_[0.0, nodes.values / 100.0 * t[1:]]            # zero rate times time: linear in between
    dates = upcoming(bank, asof)
    if not dates:
        return pd.DataFrame()
    d0 = (dates[0] - asof).days
    acc_prev, day_prev = np.log1p(overnight / 100.0 / 365.0) * d0, d0      # the fixing, compounded daily, until the meeting
    post = {}
    horizon = t[-1] * 365
    ends = dates[1:] + [dates[-1] + timedelta(days=42)]
    for m, e in zip(dates, ends):
        de = (e - asof).days
        if de > horizon:
            break
        acc = float(np.interp(de / 365.0, t, zt))
        fwd_cc = (acc - acc_prev) / ((de - day_prev) / 365.0)
        post[m] = ((np.exp(fwd_cc / 365.0) - 1) * 365.0 * 100.0, "BoE fitted curve")
        acc_prev, day_prev = acc, de
    return _steps(bank, asof, overnight, post)


def merge(primary: pd.DataFrame, fallback: pd.DataFrame, bank: str, asof: date, overnight: float) -> pd.DataFrame:
    """Traded steps where they exist, the fallback elsewhere, re-chained so each move is against the step before."""
    post = {}
    for df in (fallback, primary):
        if df is not None and not df.empty:
            for _, r in df.iterrows():
                post[r["Meeting"].date()] = (float(r["Rate after"]), r["Source"])
    return _steps(bank, asof, overnight, post)


def headline(path: pd.DataFrame, name: str) -> str:
    """One plain line: what is priced for the next meeting and by the end of the path."""
    if path is None or path.empty:
        return "No pricing available."
    a, z = path.iloc[0], path.iloc[-1]
    verb = "hike" if a["Move (bp)"] > 0 else "cut"
    first = (f"{abs(a['Move (bp)']):.0f}bp of a {verb} is priced for {a['Meeting']:%d %B}"
             f" ({min(abs(a['Share of 25bp']), 999):.0f}% of a 25bp move)")
    peak = path.loc[path["Rate after"].idxmax()] if z["Total (bp)"] >= 0 else path.loc[path["Rate after"].idxmin()]
    return (f"{first}. {name} is priced at {peak['Rate after']:.2f}% after the {peak['Meeting']:%B %Y} meeting, "
            f"{peak['Total (bp)']:+.0f}bp from today.")
