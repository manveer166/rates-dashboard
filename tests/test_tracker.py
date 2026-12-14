"""The Tracker: what is kept from a browser batch, and that pointer events stay out of the page-view counts.
Every name and figure here is made up."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard.components import beta_users as bu  # noqa: E402
from dashboard.components import tracker  # noqa: E402

BATCH = {"id": "abc-1", "page": "Backtester", "w": 1440, "h": 800, "t0": 1797000000000, "sc": 0.42,
         "clicks": [{"t": 1797000001000, "x": 0.141, "y": 0.36, "sy": 0.1, "page": "Backtester", "tag": "BUTTON", "label": "  Run   backtest ",
                     "tid": "stBaseButton-secondary", "href": ""},
                    {"x": "nope", "y": 0.2}, {"x": 1.7, "y": -3, "tag": "a", "label": "x" * 300, "href": "/Spreads"}, "junk"],
         "pts": [[0, 0.1, 0.2], [220, 0.11, 0.21], [440, 2, 0.5], ["bad", 0.1, 0.1], [1, 2]]}


def test_a_batch_is_cut_down_to_its_clicks_and_one_trail():
    ev = tracker.clean(BATCH)
    assert [e["action"] for e in ev] == ["click", "click", "pointer"]
    c = ev[0]["extra"]
    assert c["tag"] == "button" and c["label"] == "Run backtest" and c["x"] == 0.141 and c["w"] == 1440 and ev[0]["page"] == "Backtester"
    assert ev[1]["extra"]["x"] == 1.0 and ev[1]["extra"]["y"] == 0.0 and len(ev[1]["extra"]["label"]) == 80   # kept inside the window, trimmed
    p = ev[2]["extra"]
    assert p["n"] == 3 and p["pts"] == [[0, 0.1, 0.2], [220, 0.11, 0.21], [440, 1.0, 0.5]] and p["sc"] == 0.42


def test_junk_keeps_nothing_and_a_flood_is_capped():
    assert tracker.clean(None) == [] and tracker.clean({"clicks": "x", "pts": [[0, 0.5, 0.5]]}) == []
    many = tracker.clean({"clicks": [{"x": 0.5, "y": 0.5}] * 500, "pts": [[i, 0.5, 0.5] for i in range(900)]})
    assert sum(e["action"] == "click" for e in many) == tracker.MAX_CLICKS and many[-1]["extra"]["n"] == tracker.MAX_POINTS


@pytest.fixture
def store(tmp_path, monkeypatch):
    from dashboard.components import supabase_client as sc
    monkeypatch.setattr(bu, "ACTIVITY_PATH", tmp_path / "activity.jsonl")
    sent = []
    monkeypatch.setattr(sc, "insert", lambda table, row, timeout=5.0: sent.append((table, row)) or True)
    monkeypatch.setattr(sc, "supabase_configured", lambda: False)
    return tmp_path / "activity.jsonl", sent


def test_pointer_events_go_in_one_write_and_stay_out_of_the_page_views(store):
    path, sent = store
    bu.log_activity("Ann@Example.com", "Backtester", action="view")
    assert bu.log_tracking("Ann@Example.com", "Backtester", tracker.clean(BATCH)) == 3
    assert len(sent) == 2 and isinstance(sent[1][1], list) and len(sent[1][1]) == 3 and "ts" not in sent[1][1][0]
    assert bu.log_tracking("", "x", tracker.clean(BATCH)) == 0 and bu.log_tracking("a@b.c", "x", [{"action": "view"}]) == 0
    assert list(bu.load_activity_df()["action"]) == ["view"]                   # the page-view counts on /Beta_Admin are untouched
    t = bu.load_tracking_df(7)
    assert sorted(t["action"]) == ["click", "click", "pointer"] and set(t["user_email"]) == {"ann@example.com"}
    clicks, moves = tracker.frames(t)
    assert len(clicks) == 2 and len(moves) == 3 and list(moves["x"]) == [0.1, 0.11, 1.0]
    top = tracker.most_clicked(clicks)
    assert set(top["Page"]) == {"Backtester"} and "Run backtest" in set(top["Clicked"]) and int(top["Clicks"].sum()) == 2


def test_the_period_leaves_out_older_events(store):
    path, _ = store
    old = {"ts": (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=10)).isoformat(), "user_email": "a@b.c", "page": "P", "action": "click",
           "extra": {"x": 0.5, "y": 0.5}}
    path.write_text(json.dumps(old) + "\n")
    assert bu.load_tracking_df(7).empty and len(bu.load_tracking_df(30)) == 1
    assert tracker.frames(bu.load_tracking_df(7))[0].empty


def test_the_database_is_asked_for_the_right_rows(monkeypatch):
    from dashboard.components import supabase_client as sc
    asked = []

    class Reply:
        status_code = 200

        def json(self):
            return []
    monkeypatch.setattr(sc, "_config", lambda: ("https://db.example", "key"))
    monkeypatch.setattr(sc.httpx, "get", lambda url, params=None, headers=None, timeout=None: asked.append(params) or Reply())
    bu.load_activity_df()
    bu.load_tracking_df(7)
    assert asked[0]["action"] == "not.in.(click,pointer)"
    assert asked[1]["action"] == "in.(click,pointer)" and asked[1]["ts"].startswith("gte.") and asked[1]["limit"] == 20000


def test_it_is_on_unless_switched_off_and_ships_with_no_notice(monkeypatch, tmp_path):
    monkeypatch.delenv("TRACKER_ENABLED", raising=False)
    assert tracker.enabled()
    monkeypatch.setenv("TRACKER_ENABLED", "false")
    assert not tracker.enabled()
    monkeypatch.setattr(tracker, "NOTICE_PATH", tmp_path / "tracker_notice.md")
    assert tracker.notice_text() == ""
    (tmp_path / "tracker_notice.md").write_text("  Our own words.  \n")
    assert tracker.notice_text() == "Our own words."
