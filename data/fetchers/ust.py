"""Every Treasury note and bond, priced: the bond-level data behind rich/cheap and the futures basis.

  prices(day)      end-of-day prices for all marketable Treasuries from the Treasury's FedInvest page
  securities()     issue details (coupon, issue date, original term) from TreasuryDirect's auction records
  universe(day)    the two joined: one row a note or bond, with its on-the-run flag

Both are official and free. FedInvest prices are the Treasury's own end-of-day marks (clean, per 100), posted
the same evening. They are marks for the Treasury's investment programmes, taken from market closes: close
enough for rich/cheap to a basis point or two, not a dealer's executable price.
"""

from __future__ import annotations

import io
import logging
import re
from datetime import date, timedelta

import pandas as pd

from data.fetchers.base import get_session, load_cache, save_cache

logger = logging.getLogger(__name__)
FEDINVEST = "https://www.treasurydirect.gov/GA-FI/FedInvest/selectSecurityPriceDate"
SEARCH = "https://www.treasurydirect.gov/TA_WS/securities/search?format=json&type={}&dateFieldName=issueDate&startDate={:%Y-%m-%d}"
ORIGINAL_YEARS = {"2-Year": 2, "3-Year": 3, "5-Year": 5, "7-Year": 7, "10-Year": 10, "20-Year": 20, "30-Year": 30}


def prices(day: date, sess=None) -> pd.DataFrame:
    """Notes and bonds priced on `day`: cusip, kind, coupon (%), maturity, price. Empty when the Treasury has
    no prices for that day (weekend, holiday, or not posted yet)."""
    key = f"fedinvest_{day:%Y%m%d}"
    cached = load_cache(key)
    if cached is not None and not cached.empty:
        return cached
    sess = sess or get_session()
    r = sess.get(FEDINVEST, timeout=40)
    tok = re.search(r'name="_csrf" value="([^"]+)"', r.text)
    if not tok:
        return pd.DataFrame()
    r = sess.post(FEDINVEST, data={"priceDate": f"{day:%Y-%m-%d}", "submit": "Show Prices", "_csrf": tok.group(1)},
                  headers={"Referer": FEDINVEST}, timeout=60)
    if r.status_code != 200 or "CUSIP" not in r.text:
        return pd.DataFrame()
    try:
        t = pd.read_html(io.StringIO(r.text))[0]
    except ValueError:
        return pd.DataFrame()
    t.columns = [str(c).strip().upper() for c in t.columns]
    t = t[t["SECURITY TYPE"].isin(["MARKET BASED NOTE", "MARKET BASED BOND"])]
    out = pd.DataFrame({
        "cusip": t["CUSIP"].astype(str),
        "kind": t["SECURITY TYPE"].str.replace("MARKET BASED ", "", regex=False).str.title(),
        "coupon": pd.to_numeric(t["RATE"].astype(str).str.rstrip("%"), errors="coerce"),
        "maturity": pd.to_datetime(t["MATURITY DATE"], format="%m/%d/%Y", errors="coerce"),
        "price": pd.to_numeric(t["END OF DAY"], errors="coerce"),
    })
    out = out[(out["price"] > 20) & out["maturity"].notna()].reset_index(drop=True)
    if not out.empty:
        save_cache(key, out)
    return out


def latest_prices(asof: date | None = None, back: int = 6, sess=None) -> tuple[pd.DataFrame, date | None]:
    """The most recent day with prices, looking back up to `back` business days."""
    asof = asof or date.today()
    sess = sess or get_session()
    for d in reversed(pd.bdate_range(asof - timedelta(days=back + 4), asof)):
        try:
            p = prices(d.date(), sess)
        except Exception as e:  # noqa: BLE001
            logger.warning("FedInvest %s failed: %s", d.date(), e)
            continue
        if not p.empty:
            return p, d.date()
    return pd.DataFrame(), None


def securities(sess=None) -> pd.DataFrame:
    """Coupon, issue date and original term of every note and bond issued in the last 31 years. Refreshed weekly."""
    key = f"ust_securities_{date.today():%G%V}"
    cached = load_cache(key)
    if cached is not None and not cached.empty:
        return cached
    sess = sess or get_session()
    rows = []
    for kind in ("Note", "Bond"):
        try:
            r = sess.get(SEARCH.format(kind, date.today() - timedelta(days=366 * 31)), timeout=120)
            r.raise_for_status()
            for x in r.json():
                rows.append({"cusip": x.get("cusip"), "issue": x.get("issueDate"), "first_issue": x.get("originalIssueDate") or x.get("issueDate"),
                             "term": x.get("originalSecurityTerm") or x.get("securityTerm"),
                             "reopening": x.get("reopening") == "Yes"})
        except Exception as e:  # noqa: BLE001
            logger.warning("TreasuryDirect %s list failed: %s", kind, e)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["issue"] = pd.to_datetime(df["issue"], errors="coerce")
    df["first_issue"] = pd.to_datetime(df["first_issue"], errors="coerce")
    g = df.sort_values("issue").groupby("cusip").agg(first_issue=("first_issue", "min"), last_issue=("issue", "max"),
                                                     term=("term", "first")).reset_index()
    g["original_years"] = g["term"].map(ORIGINAL_YEARS)
    save_cache(key, g)
    return g


def universe(asof: date | None = None) -> tuple[pd.DataFrame, date | None]:
    """Priced notes and bonds with issue details and an on-the-run flag (the newest issue of each original term)."""
    sess = get_session()
    px, day = latest_prices(asof, sess=sess)
    if px.empty:
        return px, None
    try:
        sec = securities(sess)
    except Exception:  # noqa: BLE001
        sec = pd.DataFrame()
    if sec.empty:
        px["original_years"], px["first_issue"], px["otr"] = float("nan"), pd.NaT, False
        return px, day
    df = px.merge(sec[["cusip", "first_issue", "original_years"]], on="cusip", how="left")
    issued = df[df["first_issue"] <= pd.Timestamp(day)]
    newest = issued.sort_values("first_issue").groupby("original_years")["cusip"].last()
    df["otr"] = df["cusip"].isin(set(newest.values))
    return df, day
