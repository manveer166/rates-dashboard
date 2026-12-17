"""ECB Statistical Data Warehouse — euro-area AAA government yield curve.

Pulls daily spot rates from the ECB's published AAA-rated euro-area government
bond yield curve (the standard EUR risk-free benchmark used by EUR rates
desks). One series per tenor; CSV format, no API key required.

Series key: YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_<tenor>

Tenors offered: 3M, 6M, 1Y, 2Y, 3Y, 5Y, 7Y, 10Y, 20Y, 30Y. Returned with annual compounding (the ECB's
own figures are continuously compounded), so they sit on the same basis as quoted bond yields and the Book.
"""

from __future__ import annotations

import io
import logging

import numpy as np
import pandas as pd

from data.fetchers.base import BaseFetcher, load_cache, save_cache

logger = logging.getLogger(__name__)

# ECB's AAA euro-area sovereign zero-coupon spot curve.  Daily, all from one
# dataset (YC), one series per tenor.
ECB_SERIES = {
    "EU_3M":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_3M",
    "EU_6M":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_6M",
    "EU_1Y":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_1Y",
    "EU_2Y":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y",
    "EU_3Y":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_3Y",
    "EU_5Y":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_5Y",
    "EU_7Y":  "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_7Y",
    "EU_10Y": "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y",
    "EU_20Y": "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_20Y",
    "EU_30Y": "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_30Y",
}

ECB_BASE = "https://data-api.ecb.europa.eu/service/data/YC/"


class ECBFetcher(BaseFetcher):
    """Fetch ECB AAA euro-area yield curve from the SDW."""

    def fetch(self) -> pd.DataFrame:
        cache_key = f"ecb_ac_{self.start:%Y%m%d}_{self.end:%Y%m%d}"   # ac: annual compounding (older caches hold cc rates)
        if self.use_cache:
            cached = load_cache(cache_key)
            if cached is not None and cached.index.max() >= self.end - pd.Timedelta(days=7):
                return cached

        frames: list[pd.Series] = []
        # One request for the whole curve: the last part of the key takes several tenors joined with "+".
        # The portal is slow some mornings, and ten separate calls used to mean ten separate timeouts.
        tenors = {v.rsplit(".", 1)[1]: k for k, v in ECB_SERIES.items()}
        stem = next(iter(ECB_SERIES.values())).rsplit(".", 1)[0]
        try:
            r = self.session.get(f"{ECB_BASE}{stem}.{'+'.join(tenors)}?format=csvdata"
                                 f"&startPeriod={self.start:%Y-%m-%d}&endPeriod={self.end:%Y-%m-%d}", timeout=90)
            r.raise_for_status()
            raw = pd.read_csv(io.StringIO(r.text))
            raw["col"] = raw["KEY"].str.rsplit(".", n=1).str[1].map(tenors)
            wide = raw.pivot_table(index="TIME_PERIOD", columns="col", values="OBS_VALUE", aggfunc="last")
            wide.index = pd.to_datetime(wide.index)
            frames = [pd.to_numeric(wide[c], errors="coerce").rename(c) for c in ECB_SERIES if c in wide.columns]
        except Exception as e:  # noqa: BLE001
            logger.warning("ECB curve in one request failed (%s); falling back to one tenor at a time", e)
        for col_name, series_key in ({} if frames else ECB_SERIES).items():
            url = (
                f"{ECB_BASE}{series_key}"
                f"?format=csvdata"
                f"&startPeriod={self.start.strftime('%Y-%m-%d')}"
                f"&endPeriod={self.end.strftime('%Y-%m-%d')}"
            )
            try:
                r = self.session.get(url, timeout=30)
                r.raise_for_status()
                df = pd.read_csv(io.StringIO(r.text))
                if "TIME_PERIOD" not in df.columns or "OBS_VALUE" not in df.columns:
                    logger.warning("ECB %s: unexpected columns %s", series_key, list(df.columns))
                    continue
                s = pd.Series(
                    pd.to_numeric(df["OBS_VALUE"], errors="coerce").values,
                    index=pd.to_datetime(df["TIME_PERIOD"]),
                    name=col_name,
                )
                frames.append(s)
                logger.info("ECB: fetched %s -> %s (%d rows)", series_key, col_name, len(s))
            except Exception as e:
                logger.warning("ECB fetch failed for %s: %s", series_key, e)
            self._sleep(0.1)

        if not frames:
            return pd.DataFrame()
        out = pd.concat(frames, axis=1).sort_index()
        out = out[~out.index.duplicated(keep="last")]
        # The ECB publishes these spot rates continuously compounded. Bonds are quoted with annual compounding
        # in the euro area, and that is how the Book marks its euro ideas, so convert: a 2.92% rate becomes 2.96%.
        out = (np.exp(out / 100.0) - 1.0) * 100.0
        save_cache(cache_key, out)
        return out
