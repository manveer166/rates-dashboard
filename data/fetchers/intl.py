"""Daily government yields outside the US, each from its own official publisher.

  Germany   Deutsche Bundesbank: term structure of listed Federal securities (Svensson fit), daily
  Japan     Ministry of Finance: JGB constant-maturity yields, daily
  UK        Bank of England fitted gilt curve (data/fetchers/boe.py), re-labelled GB_* for the older pages
  Euro AAA  European Central Bank (data/fetchers/ecb.py)

These replace the OECD monthly series the dashboard used to read from FRED, which ran four to six weeks
behind. All are free and need no key. Each is a day behind by publication.
"""

from __future__ import annotations

import io
import logging

import pandas as pd

from data.fetchers.base import BaseFetcher, load_cache, save_cache

logger = logging.getLogger(__name__)

BUBA = ("https://api.statistiken.bundesbank.de/rest/download/BBSIS/"
        "D.I.ZAR.ZI.EUR.S1311.B.A604.R{:02d}XX.R.A.A._Z._Z.A?format=csv&lang=en")
BUBA_TENORS = {1: "DE_1Y", 2: "DE_2Y", 5: "DE_5Y", 10: "DE_10Y", 30: "DE_30Y"}
MOF_NOW = "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv"
MOF_ALL = "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/jgbcme_all.csv"
MOF_TENORS = {"2Y": "JP_2Y", "5Y": "JP_5Y", "10Y": "JP_10Y", "30Y": "JP_30Y"}


def _fresh(cached, end, days: int = 4) -> bool:
    return cached is not None and not cached.empty and cached.index.max() >= end - pd.Timedelta(days=days)


class BundesbankFetcher(BaseFetcher):
    """German Federal securities: fitted zero-coupon yields at 1, 2, 5, 10 and 30 years."""

    def fetch(self) -> pd.DataFrame:
        key = f"buba_{self.start:%Y%m%d}"
        cached = load_cache(key) if self.use_cache else None
        if _fresh(cached, self.end):
            return cached
        out = {}
        for yrs, col in BUBA_TENORS.items():
            try:
                r = self.session.get(BUBA.format(yrs), timeout=30)
                r.raise_for_status()
                rows = [ln.split(",") for ln in r.text.splitlines() if ln[:4].isdigit() and ln[4] == "-"]
                s = pd.Series({pd.Timestamp(a[0]): pd.to_numeric(a[1], errors="coerce") for a in rows}, name=col)
                out[col] = s.dropna()
            except Exception as e:  # noqa: BLE001
                logger.warning("Bundesbank %s failed: %s", col, e)
        if not out:
            return cached if cached is not None else pd.DataFrame()
        df = pd.DataFrame(out).sort_index().loc[self.start:self.end]
        save_cache(key, df)
        return df


class MoFJapanFetcher(BaseFetcher):
    """JGB constant-maturity yields from Japan's Ministry of Finance."""

    @staticmethod
    def _parse(text: str) -> pd.DataFrame:
        lines = text.splitlines()
        head = next(i for i, ln in enumerate(lines) if ln.startswith("Date"))
        df = pd.read_csv(io.StringIO("\n".join(lines[head:])), na_values=["-", ""])
        df = df[df["Date"].astype(str).str.match(r"^\d{4}/\d{1,2}/\d{1,2}$", na=False)]
        df.index = pd.to_datetime(df.pop("Date"), format="%Y/%m/%d")
        return df[[c for c in MOF_TENORS if c in df.columns]].apply(pd.to_numeric, errors="coerce").rename(columns=MOF_TENORS)

    def fetch(self) -> pd.DataFrame:
        key = f"mof_{self.start:%Y%m%d}"
        cached = load_cache(key) if self.use_cache else None
        if _fresh(cached, self.end):
            return cached
        parts = []
        for url in (MOF_ALL, MOF_NOW):
            try:
                r = self.session.get(url, timeout=40)
                r.raise_for_status()
                parts.append(self._parse(r.content.decode("shift_jis", errors="ignore")))
            except Exception as e:  # noqa: BLE001
                logger.warning("MoF Japan %s failed: %s", url.rsplit("/", 1)[-1], e)
        if not parts:
            return cached if cached is not None else pd.DataFrame()
        df = pd.concat(parts).sort_index()
        df = df[~df.index.duplicated(keep="last")].loc[self.start:self.end]
        save_cache(key, df)
        return df


class GiltFetcher(BaseFetcher):
    """Bank of England gilt curve under both names: UK_* (new pages) and GB_* (pages written for FRED)."""

    def fetch(self) -> pd.DataFrame:
        from data.fetchers.boe import BoEFetcher
        uk = BoEFetcher(self.start.strftime("%Y-%m-%d"), self.end.strftime("%Y-%m-%d"), use_cache=self.use_cache).fetch()
        if uk is None or uk.empty:
            return pd.DataFrame()
        for t in ("2Y", "5Y", "10Y", "30Y"):
            if f"UK_{t}" in uk.columns:
                uk[f"GB_{t}"] = uk[f"UK_{t}"]
        return uk


BOE_IADB = ("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes"
            "&Datefrom={:%d/%b/%Y}&Dateto=now&SeriesCodes=IUDSOIA,IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
ECB_ESTR = ("https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT?format=csvdata"
            "&startPeriod={:%Y-%m-%d}")


class OvernightFetcher(BaseFetcher):
    """SONIA and Bank Rate (Bank of England database) and €STR (ECB): the fixings meeting pricing starts from."""

    def fetch(self) -> pd.DataFrame:
        key = f"overnight_{self.start:%Y%m%d}"
        cached = load_cache(key) if self.use_cache else None
        if _fresh(cached, self.end, days=3):
            return cached
        parts = []
        try:
            r = self.session.get(BOE_IADB.format(self.start), timeout=40)
            r.raise_for_status()
            uk = pd.read_csv(io.StringIO(r.text))
            uk.index = pd.to_datetime(uk.pop("DATE"), format="%d %b %Y")
            parts.append(uk.rename(columns={"IUDSOIA": "UK_SONIA", "IUDBEDR": "UK_BANK_RATE"})
                           .apply(pd.to_numeric, errors="coerce"))
        except Exception as e:  # noqa: BLE001
            logger.warning("BoE SONIA / Bank Rate failed: %s", e)
        try:
            r = self.session.get(ECB_ESTR.format(self.start), timeout=40)
            r.raise_for_status()
            eu = pd.read_csv(io.StringIO(r.text))
            parts.append(pd.Series(pd.to_numeric(eu["OBS_VALUE"], errors="coerce").values,
                                   index=pd.to_datetime(eu["TIME_PERIOD"]), name="EU_ESTR").to_frame())
        except Exception as e:  # noqa: BLE001
            logger.warning("ECB €STR failed: %s", e)
        if not parts:
            return cached if cached is not None else pd.DataFrame()
        df = pd.concat(parts, axis=1).sort_index().loc[self.start:self.end]
        save_cache(key, df)
        return df
