"""Cached loaders for the desk pages: traded swaps, meeting pricing, futures and intraday prints.

Each loader returns an empty frame rather than raising, so a page can say plainly what is missing.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st


@st.cache_data(ttl=1800, show_spinner=False)
def swap_curve() -> pd.DataFrame:
    """Traded swap closes by day (SOFR_*, ESTR_*, SONIA_*, EURIBOR_*), topped up if the store is behind."""
    from data.fetchers import sdr
    try:
        cur = sdr.load_curve()
        target = (pd.Timestamp.today().normalize() - pd.tseries.offsets.BDay(1))
        if cur.empty or cur.index.max() < target:
            sdr.update_store(days=sdr.gap_days(cur))
            cur = sdr.load_curve()
        return sdr.despike(cur) if not cur.empty else cur
    except Exception:  # noqa: BLE001
        return pd.DataFrame()


@st.cache_data(ttl=1800, show_spinner=False)
def swap_counts() -> pd.DataFrame:
    from data.fetchers import sdr
    return sdr.load_counts()


@st.cache_data(ttl=1800, show_spinner=False)
def meeting_trades() -> pd.DataFrame:
    from data.fetchers import sdr
    swap_curve()            # makes sure the store has been topped up first
    return sdr.load_meetings()


@st.cache_data(ttl=600, show_spinner=False)
def fed_funds() -> pd.DataFrame:
    from data.fetchers import market
    return market.fed_funds_strip()


@st.cache_data(ttl=600, show_spinner=False)
def sofr_futures() -> pd.DataFrame:
    from data.fetchers import market
    return market.sofr_strip()


@st.cache_data(ttl=3600, show_spinner=False)
def boe_ois_short() -> pd.DataFrame:
    from data.fetchers import boe
    try:
        return boe.fetch_ois_short_end()
    except Exception:  # noqa: BLE001
        return pd.DataFrame()


@st.cache_data(ttl=300, show_spinner=False)
def live() -> pd.DataFrame:
    """Delayed prints for Treasury futures and the Cboe yield indices: last, previous close, time."""
    from data.fetchers import market
    return market.intraday()


def last(master: pd.DataFrame, col: str, default=None):
    """Latest real value of a column and its date, or (default, None)."""
    if master is None or col not in master.columns:
        return default, None
    s = master[col].dropna()
    return (float(s.iloc[-1]), s.index[-1]) if len(s) else (default, None)


def today() -> date:
    return date.today()
