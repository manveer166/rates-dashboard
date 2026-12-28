"""Which feeds are arriving and which have stopped.

The pipeline calls ``record`` on every load, before it forward-fills anything, and saves each series' last
real print plus any source that raised. ``report`` grades each family of series against how late its
publisher normally runs, and ``problems`` is the short list the dashboard shows as a warning.

A feed that dies used to vanish quietly: FRED dropped the ICE swap rates and the MOVE index, the fetch logged
a warning nobody read, and the swap-spread and implied-vol pages went blank. Now it is named on screen.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

FILE = Path(__file__).parent / "cache" / "freshness.json"

# family: (a column that stands for it, business days it may run behind, who publishes it)
FAMILIES = {
    "US Treasury curve":        ("10Y", 2, "Treasury.gov"),
    "SOFR swap curve":          ("SOFR_10Y", 3, "DTCC swap repository (traded)"),
    "€STR swap curve":          ("ESTR_2Y", 4, "DTCC swap repository (traded)"),
    "SONIA swap curve":         ("SONIA_2Y", 4, "DTCC swap repository (traded)"),
    "Gilt curve":               ("GB_10Y", 3, "Bank of England"),
    "Bund curve":               ("DE_10Y", 3, "Deutsche Bundesbank"),
    "JGB curve":                ("JP_10Y", 3, "Japan Ministry of Finance"),
    "Euro AAA curve":           ("EU_10Y", 3, "European Central Bank"),
    "SOFR and repo fixings":    ("SOFR", 3, "New York Fed"),
    "TIPS and breakevens":      ("BREAKEVEN_10Y", 3, "Treasury.gov via FRED"),
    "MOVE (rates implied vol)": ("MOVE", 3, "ICE, copy from Yahoo"),
    "VIX":                      ("VIX", 4, "Cboe via FRED"),
    "Credit spreads":           ("IG_OAS", 4, "ICE BofA via FRED"),
    "FX":                       ("USD_EUR", 7, "Federal Reserve H.10 via FRED"),
    "Futures positioning":      ("COT_10Y_NET_LEV", 9, "CFTC (weekly)"),
    "Swiss 10Y":                ("CH_10Y", 50, "OECD via FRED (monthly)"),
}


def record(master: pd.DataFrame, errors: dict | None = None) -> None:
    """Save the last non-null date of every column, and the sources that failed."""
    last = {}
    for c in master.columns:
        i = master[c].last_valid_index()
        if i is not None:
            last[c] = pd.Timestamp(i).strftime("%Y-%m-%d")
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "last": last,
                                "errors": errors or {}}, indent=1))


FILLED = 3      # data/pipeline.py carries a missing value forward this many rows before it saves the master


def _last_in_master(s: pd.Series):
    """The last real print of a column in the saved master, which has gaps filled forward. A column that ends
    before the master does was filled the full number of rows first, so step back over them."""
    i = s.last_valid_index()
    if i is None or i == s.index[-1]:
        return i
    return s.index[max(0, s.index.get_loc(i) - FILLED)]


def _saved() -> dict:
    """The record kept at the last load here. The live dashboard takes its master from the Mac without one, so a
    record well older than the master belongs to other data and is ignored."""
    try:
        master = FILE.with_name("master.parquet")
        if master.exists() and master.stat().st_mtime > FILE.stat().st_mtime + 3600:
            return {}
        return json.loads(FILE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def report(master: pd.DataFrame | None = None, today=None) -> pd.DataFrame:
    """One row a family: last print, business days behind, what is allowed, and a status of
    'on time', 'late' (up to twice the allowance), 'stopped' or 'missing'."""
    saved = _saved().get("last", {})
    today = pd.Timestamp(today or datetime.now().date())
    rows = []
    for fam, (col, allowed, publisher) in FAMILIES.items():
        last = saved.get(col)
        if last is None and master is not None and col in master.columns:
            i = _last_in_master(master[col])
            last = pd.Timestamp(i).strftime("%Y-%m-%d") if i is not None else None
        if last is None:
            rows.append({"Feed": fam, "Last print": None, "Days behind": None, "Allowed": allowed,
                         "Status": "missing", "Publisher": publisher})
            continue
        behind = max(0, int(np.busday_count(pd.Timestamp(last).date(), today.date())))
        status = "on time" if behind <= allowed else ("late" if behind <= 2 * allowed + 1 else "stopped")
        rows.append({"Feed": fam, "Last print": last, "Days behind": behind, "Allowed": allowed,
                     "Status": status, "Publisher": publisher})
    return pd.DataFrame(rows)


def problems(master: pd.DataFrame | None = None) -> list[str]:
    """Plain lines for the feeds that are missing or have stopped, plus any source that raised."""
    out = []
    rep = report(master)
    for _, r in rep[rep["Status"].isin(["missing", "stopped"])].iterrows():
        out.append(f"{r['Feed']}: no data" if r["Status"] == "missing"
                   else f"{r['Feed']}: last print {r['Last print']}, {r['Days behind']} business days ago")
    for src, err in _saved().get("errors", {}).items():
        out.append(f"{src} did not load ({err})")
    return out


def running_late(master: pd.DataFrame | None = None, today=None) -> list[str]:
    """Plain lines for feeds past their usual delay but not yet counted as stopped. A run of public holidays
    can put a healthy feed here, so the dashboard shows these as a notice, not a warning."""
    rep = report(master, today)
    return [f"{r['Feed']}: last print {r['Last print']}, {int(r['Days behind'])} business days ago ({r['Publisher']})"
            for _, r in rep[rep["Status"] == "late"].iterrows()]
