"""
Master data pipeline: orchestrates all fetchers and produces
a single clean DataFrame consumed by all analysis modules.

Sources (in merge priority order — later sources fill gaps, not overwrite):
  1. Treasury.gov  — US Treasury par yields (primary, daily)
  2. FRED           — SOFR swaps, credit OAS, intl yields, macro  (daily/monthly)
  3. NY Fed         — SOFR/TGCR/BGCR rates, SOMA holdings (daily)
  4. CFTC           — Commitment of Traders positioning (weekly, forward-filled)
  5. DTCC           — SDR swap activity (best-effort, daily)
  6. DTCC SDR       — traded swap curves: SOFR, €STR, SONIA, Euribor (daily)
  7. Bundesbank, Bank of England, Japan MoF, ECB — daily Bund, gilt, JGB and euro AAA yields
  8. Yahoo          — MOVE and VXTLT implied vol indices (daily)
  9. EODHD          — Government bond yields, VIX, supplementary  (daily, paid API)

Every load writes data/cache/freshness.json: the last real print of each series before any forward-fill,
and any source that failed. data/freshness.py turns that into the warning the dashboard shows, so a feed
that stops arriving is named on screen instead of being dropped without a word.
"""

import logging

import pandas as pd

from data.fetchers.fred import FREDFetcher
from data.fetchers.treasury import TreasuryFetcher
from data.fetchers.nyfed import NYFedFetcher
from data.fetchers.cftc import CFTCFetcher
from data.fetchers.dtcc import DTCCFetcher
from data.fetchers.eodhd import EODHDFetcher
from data.fetchers.sdr import SDRFetcher
from data.fetchers.intl import BundesbankFetcher, MoFJapanFetcher, GiltFetcher, OvernightFetcher
from data.fetchers.ecb import ECBFetcher
from data.fetchers.market import VolIndexFetcher

logger = logging.getLogger(__name__)


class DataPipeline:
    """
    Orchestrates Treasury + FRED + EODHD fetchers, merges into one master
    DataFrame, applies alignment and forward-fill.
    """

    def __init__(
        self,
        start_date: str,
        end_date: str,
        use_cache: bool = True,
    ):
        self.start_date = start_date
        self.end_date   = end_date
        self.use_cache  = use_cache
        self.errors: dict[str, str] = {}

    def _safe_fetch(self, name: str, fetcher_cls) -> pd.DataFrame:
        """Fetch from a non-critical source; return empty DataFrame on failure."""
        try:
            result = fetcher_cls(
                self.start_date, self.end_date, use_cache=self.use_cache
            ).fetch()
            logger.info(f"{name} rows: {len(result)}, cols: {list(result.columns)}")
            if result is None or result.empty:
                self.errors[name] = "returned no data"
                return pd.DataFrame()
            result.index = pd.to_datetime(result.index)
            return result
        except Exception as e:
            logger.warning(f"{name} fetch failed (non-fatal): {e}")
            self.errors[name] = str(e)[:200]
            return pd.DataFrame()

    def load(self) -> pd.DataFrame:
        logger.info("DataPipeline: starting load")

        # 1. Fetch from each source
        treasury = TreasuryFetcher(
            self.start_date, self.end_date, use_cache=self.use_cache
        ).fetch()
        logger.info(f"Treasury rows: {len(treasury)}, cols: {list(treasury.columns)}")

        fred = FREDFetcher(
            self.start_date, self.end_date, use_cache=self.use_cache
        ).fetch()
        logger.info(f"FRED rows: {len(fred)}, cols: {list(fred.columns)}")

        nyfed = self._safe_fetch("NYFed", NYFedFetcher)
        cftc  = self._safe_fetch("CFTC",  CFTCFetcher)
        # The old DTCC "swap activity" endpoint was withdrawn; traded swap curves now come from SDRFetcher below.
        dtcc  = pd.DataFrame()

        sdr   = self._safe_fetch("DTCC swaps", SDRFetcher)
        bund  = self._safe_fetch("Bundesbank", BundesbankFetcher)
        gilt  = self._safe_fetch("Bank of England", GiltFetcher)
        jgb   = self._safe_fetch("Japan MoF", MoFJapanFetcher)
        ecb   = self._safe_fetch("ECB", ECBFetcher)
        vol   = self._safe_fetch("Yahoo vol indices", VolIndexFetcher)
        ovn   = self._safe_fetch("SONIA and €STR fixings", OvernightFetcher)

        try:
            eodhd = EODHDFetcher(
                self.start_date, self.end_date, use_cache=self.use_cache
            ).fetch()
        except Exception as e:  # noqa: BLE001
            self.errors["EODHD"] = str(e)[:200]
            eodhd = pd.DataFrame()
        logger.info(f"EODHD rows: {len(eodhd)}, cols: {list(eodhd.columns)}")

        # 2. Merge on date index (outer join keeps all trading days).
        #    Treasury.gov is the primary source; FRED adds SOFR/credit/macro;
        #    NY Fed adds authoritative SOFR/repo rates; CFTC adds positioning;
        #    DTCC adds swap activity (best-effort); EODHD fills remaining gaps.
        #    The official daily publishers come before EODHD so their numbers win where both exist.
        sources = [df for df in (treasury, fred, nyfed, cftc, dtcc, sdr, bund, gilt, jgb, ecb, vol, ovn, eodhd)
                   if df is not None and not df.empty]

        if not sources:
            logger.error("No data fetched from any source.")
            return pd.DataFrame()

        master = sources[0]
        for other in sources[1:]:
            # combine_first keeps existing values and only fills NaN gaps
            master = master.combine_first(other)

        # 3. Ensure datetime index and sort
        master.index = pd.to_datetime(master.index)
        master = master.sort_index()

        # 4. Remove duplicate index entries (can occur at month boundaries)
        master = master[~master.index.duplicated(keep="last")]

        # 4b. Record each series' last real print before anything is filled forward.
        try:
            from data.freshness import record
            record(master, self.errors)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"freshness record failed: {e}")

        # 5. Forward-fill up to 3 days (covers weekends / single-day holidays)
        #    Do NOT use unlimited fill — genuine missing data exists.
        master = master.ffill(limit=3)

        # 6. Drop rows where ALL core treasury tenors are NaN (non-trading days)
        core_cols = [c for c in ["2Y", "5Y", "10Y", "30Y"] if c in master.columns]
        if core_cols:
            master = master.dropna(subset=core_cols, how="all")

        # 7. Filter to requested date range (fetchers may return slightly wider range)
        master = master.loc[self.start_date:self.end_date]

        logger.info(f"Master DataFrame: {len(master)} rows, {master.shape[1]} columns")
        return master
