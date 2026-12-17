"""Bank of England — UK gilt nominal yields from the BoE fitted (GLC) spot curve.

Until Dec 2026 this fetcher read the IADB series IUDSNPY / IUDMNPY / IUDLNPY and
labelled them 2Y / 5Y / 10Y. Per the BoE's own series descriptions they are the
5Y / 10Y / 20Y *nominal par* yields, so every UK tenor on the dashboard was one
step too long. The curve now comes from the Bank's published yield-curve files:

  latest-yield-curve-data.zip   current month, refreshed daily (~0.3 MB)
  glcnominalddata.zip           history by period (~40 MB), cached once a month

Sheet "4. spot curve" gives spot (zero-coupon) yields by maturity in years. The
BoE publishes them continuously compounded; they are converted to semi-annual
compounding here so they sit on the same basis as gilt and UST quotes.
Free, no key required.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from datetime import date

import numpy as np
import pandas as pd

from data.fetchers.base import BaseFetcher, load_cache, save_cache

logger = logging.getLogger(__name__)

GLC_URL = "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/"
LATEST_ZIP = "latest-yield-curve-data.zip"
ARCHIVE_ZIP = "glcnominalddata.zip"
FILE_TAG = "GLC Nominal daily data"

# Maturity in months -> column. Column names are unchanged for existing pages.
UK_TENORS = {24: "UK_2Y", 36: "UK_3Y", 60: "UK_5Y", 84: "UK_7Y",
             120: "UK_10Y", 240: "UK_20Y", 360: "UK_30Y"}


def _cc_to_semiannual(y_pct):
    """Continuously compounded % -> semi-annually compounded %."""
    return 200.0 * (np.exp(np.asarray(y_pct, dtype=float) / 200.0) - 1.0)


def _spot_sheet(buf) -> pd.DataFrame:
    raw = pd.read_excel(buf, sheet_name="4. spot curve", header=None)
    months = [round(float(m) * 12) for m in raw.iloc[3, 1:]]
    body = raw.iloc[5:]
    body = body[pd.to_datetime(body[0], errors="coerce").notna()]
    out = pd.DataFrame(body.iloc[:, 1:].apply(pd.to_numeric, errors="coerce").values,
                       index=pd.to_datetime(body[0]), columns=months)
    out = out.loc[:, ~out.columns.duplicated()]
    res = pd.DataFrame({name: out[m] for m, name in UK_TENORS.items() if m in out.columns})
    res.index.name = "DATE"
    return res


def _workbooks(zf: zipfile.ZipFile, start_year: int, current_month: bool) -> list[str]:
    names = []
    for n in zf.namelist():
        if not (n.startswith(FILE_TAG) and n.endswith(".xlsx")):
            continue
        if current_month:
            if "current month" in n:
                names.append(n)
            continue
        m = re.search(r"(\d{4}) to (\d{4}|present)", n)
        if m:
            hi = date.today().year if m.group(2) == "present" else int(m.group(2))
            if hi >= start_year:
                names.append(n)
    return names


class BoEFetcher(BaseFetcher):
    """UK gilt spot yields 2Y–30Y (semi-annual) from the BoE GLC files."""

    def _zip(self, name: str) -> zipfile.ZipFile:
        r = self.session.get(GLC_URL + name, timeout=120, allow_redirects=True)
        r.raise_for_status()
        return zipfile.ZipFile(io.BytesIO(r.content))

    def _archive(self, start_year: int) -> pd.DataFrame:
        """History before the current month. The BoE updates these files on the
        second working day of each month, so one download per month is enough."""
        key = f"boe_glc_archive_{date.today():%Y%m}_{start_year}"
        cached = load_cache(key)
        if cached is not None and not cached.empty:
            return cached
        zf = self._zip(ARCHIVE_ZIP)
        parts = [_spot_sheet(io.BytesIO(zf.read(n))) for n in _workbooks(zf, start_year, False)]
        df = pd.concat(parts).sort_index() if parts else pd.DataFrame()
        if not df.empty:
            save_cache(key, df)
        return df

    def fetch(self) -> pd.DataFrame:
        cache_key = f"boe_glc_{self.start.strftime('%Y%m%d')}_{self.end.strftime('%Y%m%d')}"
        if self.use_cache:
            cached = load_cache(cache_key)
            if cached is not None and cached.index.max() >= self.end - pd.Timedelta(days=7):
                return cached

        parts = []
        try:
            zf = self._zip(LATEST_ZIP)
            parts += [_spot_sheet(io.BytesIO(zf.read(n))) for n in _workbooks(zf, 0, True)]
        except Exception as e:
            logger.warning("BoE latest curve fetch failed: %s", e)
        first = min((p.index.min() for p in parts if not p.empty), default=None)
        if first is None or first > self.start:
            try:
                parts.insert(0, self._archive(self.start.year))
            except Exception as e:
                logger.warning("BoE archive curve fetch failed: %s", e)
        parts = [p for p in parts if not p.empty]
        if not parts:
            return pd.DataFrame()

        df = pd.concat(parts).sort_index()
        df = df[~df.index.duplicated(keep="last")]  # the current-month file wins
        df = df.loc[(df.index >= self.start) & (df.index <= self.end)].dropna(how="all")
        df = df.apply(lambda c: pd.Series(_cc_to_semiannual(c.values), index=c.index))
        df.index.name = "DATE"

        logger.info("BoE GLC: fetched %d rows for %s", len(df), list(df.columns))
        save_cache(cache_key, df)
        return df


def fetch_ois_short_end(session=None) -> pd.DataFrame:
    """The Bank's fitted SONIA OIS curve at monthly maturities out to five years, for the current month:
    one row a day, columns = maturity in months, continuously compounded %. This is the curve meeting
    pricing is read from when no meeting-dated swap traded."""
    from data.fetchers.base import get_session
    session = session or get_session()
    r = session.get(GLC_URL + LATEST_ZIP, timeout=120, allow_redirects=True)
    r.raise_for_status()
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    parts = []
    for n in zf.namelist():
        if n.startswith("OIS daily data") and "current month" in n and n.endswith(".xlsx"):
            raw = pd.read_excel(io.BytesIO(zf.read(n)), sheet_name="3. spot, short end", header=None)
            head = next(i for i in range(8) if pd.to_numeric(raw.iloc[i, 1:6], errors="coerce").notna().all())
            months = [int(round(float(m))) for m in raw.iloc[head, 1:]]
            body = raw.iloc[head + 1:]
            body = body[pd.to_datetime(body[0], errors="coerce").notna()]
            parts.append(pd.DataFrame(body.iloc[:, 1:].apply(pd.to_numeric, errors="coerce").values,
                                      index=pd.to_datetime(body[0]), columns=months))
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts).sort_index()
    return df[~df.index.duplicated(keep="last")].dropna(how="all")
