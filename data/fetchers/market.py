"""Exchange and index prices from Yahoo Finance: the pieces no official publisher gives away.

  MOVE, VXTLT        rates implied vol indices (daily closes)
  ZQ, SR3            CME fed funds and three-month SOFR futures, by contract (delayed about 10 minutes)
  ZT ZF ZN TN ZB UB  Treasury futures, front contract, with five-minute bars for the current session

Yahoo is an unofficial copy, so every caller treats it as best-effort: an empty frame, never an exception.
"""

from __future__ import annotations

import logging
import warnings
from datetime import date

import pandas as pd

from data.fetchers.base import BaseFetcher, load_cache, save_cache

logger = logging.getLogger(__name__)
MONTH_CODES = "FGHJKMNQUVXZ"
VOL_INDICES = {"MOVE": "^MOVE", "VXTLT": "^VXTLT"}
UST_FUTURES = {"ZT=F": ("2Y", 2), "ZF=F": ("5Y", 5), "ZN=F": ("10Y", 10), "TN=F": ("Ultra 10Y", 10),
               "ZB=F": ("30Y", 30), "UB=F": ("Ultra 30Y", 30)}
YIELD_INDICES = {"^IRX": "3M", "^FVX": "5Y", "^TNX": "10Y", "^TYX": "30Y"}


def _yf():
    import yfinance as yf
    return yf


def closes(symbols: list[str], period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """Close prices, one column a symbol; empty on any failure."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = _yf().download(symbols, period=period, interval=interval, progress=False, threads=True,
                                auto_adjust=False)
        if df is None or df.empty:
            return pd.DataFrame()
        out = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].set_axis(symbols[:1], axis=1)
        return out.dropna(how="all")
    except Exception as e:  # noqa: BLE001
        logger.warning("Yahoo %s failed: %s", symbols[:3], e)
        return pd.DataFrame()


def ff_symbol(year: int, month: int) -> str:
    return f"ZQ{MONTH_CODES[month - 1]}{year % 100:02d}.CBT"


def sr3_symbol(year: int, month: int) -> str:
    return f"SR3{MONTH_CODES[month - 1]}{year % 100:02d}.CME"


def fed_funds_strip(asof: date | None = None, months: int = 18) -> pd.DataFrame:
    """Fed funds futures by contract month: month start, implied average rate (100 less price), last print."""
    asof = asof or date.today()
    ms = pd.period_range(pd.Period(asof, "M"), periods=months, freq="M")
    syms = {ff_symbol(p.year, p.month): p for p in ms}
    px = closes(list(syms), period="1mo")
    rows = []
    for s, p in syms.items():
        if s in px.columns and px[s].notna().any():
            c = px[s].dropna()
            rows.append({"contract": s.split(".")[0], "month": p.to_timestamp(), "price": float(c.iloc[-1]),
                         "rate": round(100 - float(c.iloc[-1]), 4), "as_of": c.index[-1],
                         "prev_rate": round(100 - float(c.iloc[-2]), 4) if len(c) > 1 else None,
                         "week_rate": round(100 - float(c.iloc[-6]), 4) if len(c) > 5 else None})
    return pd.DataFrame(rows)


def sofr_strip(asof: date | None = None, quarters: int = 20) -> pd.DataFrame:
    """Three-month SOFR futures by quarterly contract: reference quarter start, implied rate."""
    asof = asof or date.today()
    q = pd.period_range(pd.Period(asof, "Q") - 1, periods=quarters + 1, freq="Q")
    syms = {sr3_symbol(p.end_time.year, p.end_time.month): p for p in q}
    px = closes(list(syms), period="1mo")
    rows = []
    for s, p in syms.items():
        if s in px.columns and px[s].notna().any():
            c = px[s].dropna()
            rows.append({"contract": s.split(".")[0], "start": p.end_time.normalize().replace(day=15),
                         "rate": round(100 - float(c.iloc[-1]), 4), "as_of": c.index[-1]})
    return pd.DataFrame(rows)


def intraday(symbols: list[str] | None = None) -> pd.DataFrame:
    """Latest price, the last print before the current session opened, and the time of the last print, for each
    symbol (five-minute bars over five days)."""
    symbols = symbols or list(UST_FUTURES) + list(YIELD_INDICES)
    bars = closes(symbols, period="5d", interval="5m")
    rows = []
    for s in symbols:
        if s not in bars.columns or bars[s].dropna().empty:
            continue
        b = bars[s].dropna()
        last_t = b.index[-1]
        # A futures session opens at 17:00 Chicago and belongs to the next trade date. The change shown is
        # against the last print before this session opened, read from the same five-minute bars: Yahoo's
        # daily bar for the current date keeps moving with the live price, so it cannot be the reference.
        local_idx = b.index.tz_convert("America/Chicago") if b.index.tz is not None else b.index
        trade_date = (local_idx[-1] + pd.Timedelta(hours=7)).normalize()
        session_open = trade_date - pd.Timedelta(hours=7)
        before = b[local_idx < session_open]
        prev = float(before.iloc[-1]) if len(before) else None
        rows.append({"symbol": s, "last": float(b.iloc[-1]), "prev_close": prev, "time": last_t})
    return pd.DataFrame(rows)


class VolIndexFetcher(BaseFetcher):
    """MOVE and VXTLT daily closes. MOVE prints outside 20 to 400 are discarded as bad ticks."""

    def fetch(self) -> pd.DataFrame:
        key = f"volidx_{self.start:%Y%m%d}"
        cached = load_cache(key) if self.use_cache else None
        if cached is not None and not cached.empty and cached.index.max() >= self.end - pd.Timedelta(days=4):
            return cached
        years = max(1, int((self.end - self.start).days / 365) + 1)
        px = closes(list(VOL_INDICES.values()), period=f"{min(years, 10)}y")
        if px.empty:
            return cached if cached is not None else pd.DataFrame()
        px = px.rename(columns={v: k for k, v in VOL_INDICES.items()})
        px.index = pd.to_datetime(px.index).tz_localize(None).normalize()
        if "MOVE" in px:
            px.loc[~px["MOVE"].between(20, 400), "MOVE"] = float("nan")
        px = px.loc[self.start:self.end]
        save_cache(key, px)
        return px
