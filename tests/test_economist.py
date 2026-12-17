"""The Economist reading list: feed parsing keeps only headline, teaser, section, date and link."""

from datetime import datetime, timezone

from data.fetchers import economist as ec

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
<item><title>
  The Fed’s next move
</title><description>&lt;p&gt;A made-up teaser about interest rates&lt;/p&gt;</description>
<link>https://www.economist.com/finance-and-economics/2026/12/17/the-feds-next-move?utm=x</link>
<guid>a</guid><pubDate>Thu, 17 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Dogs and fireworks</title><description>A made-up teaser</description>
<link>https://www.economist.com/culture/2026/12/16/dogs</link>
<guid>b</guid><pubDate>Wed, 16 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title></title><link>https://www.economist.com/x/1</link></item>
</channel></rss>""".encode("utf-8")


def test_parse_keeps_only_the_listing():
    items = ec.parse_feed(FEED, "latest")
    assert len(items) == 2                      # the untitled item is dropped
    a = items[0]
    assert set(a) == {"link", "title", "teaser", "section", "published", "topics", "feeds"}
    assert a["title"] == "The Fed’s next move"  # bytes in, so the apostrophe survives
    assert a["teaser"] == "A made-up teaser about interest rates"
    assert a["link"].endswith("the-feds-next-move")  # query string dropped
    assert a["section"] == "finance-and-economics"
    assert a["published"] == "2026-12-17T10:00:00+00:00"
    assert "Rates & central banks" in a["topics"]


def test_importance():
    fed, dogs = ec.parse_feed(FEED, "latest")
    assert ec.is_important(fed) and ec.is_rates(fed)
    assert not ec.is_important(dogs) and not ec.is_rates(dogs)


def test_merge_dedupes_and_sorts():
    now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    first = ec.merge({"items": []}, ec.parse_feed(FEED, "latest"), now)
    again = ec.merge(first, ec.parse_feed(FEED, "finance-and-economics"), now)
    assert len(again["items"]) == 2
    assert again["items"][0]["published"] > again["items"][1]["published"]
    assert again["items"][0]["feeds"] == ["finance-and-economics", "latest"]
    assert again["items"][0]["first_seen"] == now.isoformat(timespec="seconds")


def test_teaser_capped():
    long = FEED.replace(b"A made-up teaser</description>", b"" + b"word " * 200 + b"</description>")
    dogs = ec.parse_feed(long, "latest")[1]
    assert len(dogs["teaser"]) <= ec.TEASER_MAX
