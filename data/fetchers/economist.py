"""The Economist's free section RSS feeds, kept as a rolling reading list.

Only what the feeds themselves publish is stored: headline, the one-line
teaser, section, date and link. Article text is never fetched or stored;
each link opens on economist.com, where M reads it with his subscription.

Files (both ignored by git):
  <store>/archive.json   every item seen, newest first, capped
  <store>/marks.json     M's stars and notes, keyed by link

<store> is agent_data/economist on the Mac, data/cache/economist elsewhere.

CLI:
  python -m data.fetchers.economist refresh   pull every feed now
  python -m data.fetchers.economist show      print the latest important ones
"""

from __future__ import annotations

import html
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parents[2]
STORE = (ROOT / "agent_data" / "economist") if (ROOT / "agent_data").is_dir() else (ROOT / "data" / "cache" / "economist")
ARCHIVE = STORE / "archive.json"
MARKS = STORE / "marks.json"

BASE = "https://www.economist.com/{}/rss.xml"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) macromanv-dashboard/1.0"

# Feeds pulled on every refresh. "latest" covers the whole site for the last
# couple of weeks; the section feeds go back further.
FEEDS = [
    "latest", "the-world-this-week", "leaders", "briefing", "finance-and-economics",
    "economic-and-financial-indicators", "business", "britain", "united-states", "europe",
    "china", "asia", "international", "by-invitation", "graphic-detail",
]

SECTION_NAMES = {
    "the-world-this-week": "The world this week", "leaders": "Leaders", "briefing": "Briefing",
    "finance-and-economics": "Finance & economics", "economic-and-financial-indicators": "Indicators",
    "business": "Business", "britain": "Britain", "united-states": "United States", "europe": "Europe",
    "china": "China", "asia": "Asia", "international": "International", "by-invitation": "By Invitation",
    "graphic-detail": "Graphic detail", "the-americas": "The Americas", "middle-east-and-africa": "Middle East & Africa",
    "science-and-technology": "Science & technology", "culture": "Culture", "podcasts": "Podcasts",
    "interactive": "Interactive", "letters": "Letters", "obituary": "Obituary", "the-world-ahead": "The World Ahead",
    "christmas-specials": "Christmas specials", "special-report": "Special report", "technology-quarterly": "Technology Quarterly",
}

# Sections that count as important whatever the topic.
CORE = {"leaders", "briefing", "finance-and-economics", "the-world-this-week", "economic-and-financial-indicators", "by-invitation"}

# Topic tags, matched on headline and teaser. The first three make an item rates-relevant.
TOPICS: dict[str, re.Pattern] = {
    "Rates & central banks": re.compile(
        r"\b(interest[- ]rates?|rate (cuts?|rises?|hikes?)|central banks?|federal reserve|the fed\b|fed['’]s|fed chair|ecb\b|"
        r"european central bank|bank of england|bank of japan|boj\b|monetary|quantitative|yields?\b|bonds?\b|gilts?\b|"
        r"treasur(y|ies)\b|term premium|bond market|mortgage rates?|borrowing costs?|interest\b|lend(ing|ers?)\b|loans?\b|credit\b|savers?\b)", re.I),
    "Inflation": re.compile(r"\b(inflation|deflation|disinflation|price pressures?|cost of living|cpi\b|wage growth)", re.I),
    "Fiscal & debt": re.compile(r"\b(budget|deficits?|public debt|government debt|national debt|fiscal|borrowing|austerity|imf\b|spending review|tax(es|ation)?\b)", re.I),
    "Growth & jobs": re.compile(r"\b(recessions?|gdp\b|economic growth|unemployment|jobs?\b|labou?r markets?|productivity|global economy|world economy)", re.I),
    "Markets & FX": re.compile(r"\b(dollar|euro\b|yen\b|yuan\b|sterling|currenc(y|ies)|stocks?\b|shares\b|equit(y|ies)|investors?|hedge funds?|private credit|banks?\b|financial markets?)", re.I),
    "Trade": re.compile(r"\b(tariffs?|trade wars?|exports?|imports?|trade deals?|protectionism)", re.I),
    "AI & tech": re.compile(r"(\bAI\b|artificial intelligence|\bchips?\b|semiconductors?|nvidia|data cent(re|er)s?)"),
}
RATES_TOPICS = {"Rates & central banks", "Inflation", "Fiscal & debt"}

KEEP_ITEMS = 3000
KEEP_DAYS = 400
TEASER_MAX = 240


def section_of(link: str) -> str:
    parts = link.split("/")
    return parts[3] if len(parts) > 3 and "economist.com" in link else ""


def section_name(slug: str) -> str:
    return SECTION_NAMES.get(slug, slug.replace("-", " ").capitalize())


def topics_of(text: str) -> list[str]:
    return [name for name, rx in TOPICS.items() if rx.search(text)]


def _clean(s: str | None) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _date(s: str | None) -> str:
    try:
        return parsedate_to_datetime(s).astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        return ""


def parse_feed(xml: bytes | str, feed: str) -> list[dict]:
    """Items from one feed: headline, teaser, link, date. Nothing else is kept.

    Pass the raw bytes: the feed declares UTF-8 but its HTTP header names no
    charset, so decoding with requests' guess turns apostrophes into mojibake."""
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        link = (it.findtext("link") or "").strip().split("?")[0]
        title = _clean(it.findtext("title"))
        if not link or not title:
            continue
        teaser = _clean(it.findtext("description"))[:TEASER_MAX]
        sec = section_of(link)
        out.append({
            "link": link,
            "title": title,
            "teaser": teaser,
            "section": sec,
            "published": _date(it.findtext("pubDate")),
            "topics": topics_of(f"{title} {teaser}"),
            "feeds": [feed],
        })
    return out


def _fetch(feed: str) -> tuple[str, list[dict], str]:
    try:
        r = requests.get(BASE.format(feed), headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
        return feed, parse_feed(r.content, feed), ""
    except Exception as e:  # one dead feed shouldn't stop the rest
        return feed, [], f"{type(e).__name__}: {e}"[:200]


def is_important(item: dict) -> bool:
    return item.get("section") in CORE or bool(RATES_TOPICS & set(item.get("topics", [])))


def is_rates(item: dict) -> bool:
    return bool(RATES_TOPICS & set(item.get("topics", [])))


def load_archive() -> dict:
    try:
        return json.loads(ARCHIVE.read_text())
    except Exception:
        return {"refreshed": "", "errors": {}, "items": []}


def merge(archive: dict, fresh: list[dict], now: datetime) -> dict:
    by_link = {it["link"]: it for it in archive.get("items", [])}
    stamp = now.isoformat(timespec="seconds")
    for it in fresh:
        old = by_link.get(it["link"])
        if old:
            old.update({k: it[k] for k in ("title", "teaser", "section", "topics") if it.get(k)})
            old["published"] = old.get("published") or it["published"]
            old["feeds"] = sorted(set(old.get("feeds", [])) | set(it["feeds"]))
        else:
            by_link[it["link"]] = {**it, "first_seen": stamp}
    cutoff = (now - timedelta(days=KEEP_DAYS)).isoformat()
    items = [it for it in by_link.values() if (it.get("published") or it.get("first_seen", "")) >= cutoff]
    items.sort(key=lambda it: it.get("published") or it.get("first_seen", ""), reverse=True)
    return {**archive, "items": items[:KEEP_ITEMS]}


def refresh(feeds: list[str] | None = None) -> dict:
    """Pull every feed, merge into the archive, save and return it."""
    feeds = feeds or FEEDS
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_fetch, feeds))
    fresh, errors = [], {}
    for feed, items, err in results:
        fresh.extend(items)
        if err:
            errors[feed] = err
    now = datetime.now(timezone.utc)
    archive = merge(load_archive(), fresh, now)
    archive["refreshed"] = now.isoformat(timespec="seconds")
    archive["errors"] = errors
    STORE.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVE.with_suffix(".tmp")
    tmp.write_text(json.dumps(archive, ensure_ascii=False, indent=0))
    tmp.replace(ARCHIVE)
    return archive


def refresh_if_stale(max_age_minutes: int = 30) -> dict:
    archive = load_archive()
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(archive["refreshed"])
        if age < timedelta(minutes=max_age_minutes) and archive.get("items"):
            return archive
    except Exception:
        pass
    return refresh()


def load_marks() -> dict:
    try:
        return json.loads(MARKS.read_text())
    except Exception:
        return {}


def save_marks(marks: dict) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in marks.items() if v.get("starred") or v.get("note")}
    tmp = MARKS.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=1))
    tmp.replace(MARKS)


def _main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "refresh"
    if cmd == "refresh":
        a = refresh()
        print(f"{len(a['items'])} items, {sum(map(is_important, a['items']))} important; "
              f"errors: {a['errors'] or 'none'}; saved to {ARCHIVE}")
        return 0 if not a["errors"] else 1
    if cmd == "show":
        a = load_archive()
        for it in [i for i in a["items"] if is_important(i)][:int(argv[2]) if len(argv) > 2 else 20]:
            print(f"{it['published'][:10]}  {section_name(it['section']):<22} {it['title']}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
