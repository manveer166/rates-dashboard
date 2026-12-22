"""The live dashboard starts from the market data the Mac publishes with the agents' feed. Made-up prices only."""

import io
import json
import os
import time

import pandas as pd

from dashboard import state


class _Resp:
    def __init__(self, ok=True, text="", content=b""):
        self.ok, self.text, self.content = ok, text, content


def _parquet() -> bytes:
    buf = io.BytesIO()
    pd.DataFrame({"10Y": [4.1, 4.2]}, index=pd.to_datetime(["2026-12-17", "2026-12-18"])).to_parquet(buf)
    return buf.getvalue()


def _serve(monkeypatch, tmp_path, written, data=None, ok=True):
    calls = []

    def get(url, timeout, headers=None):
        calls.append(url.rsplit("/", 2)[-1])
        if url.endswith("stamp.json"):
            return _Resp(ok, json.dumps({"written": written}))
        return _Resp(ok, content=_parquet() if data is None else data)

    import requests
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(state, "CACHE_DIR", tmp_path)
    monkeypatch.delenv("MACROMANV_DESK", raising=False)
    return calls


def test_cold_start_takes_the_macs_copy_with_its_age(monkeypatch, tmp_path):
    written = time.time() - 7200
    _serve(monkeypatch, tmp_path, written)
    assert state.sync_market_from_feed() is True
    m = tmp_path / "master.parquet"
    assert pd.read_parquet(m)["10Y"].iloc[-1] == 4.2
    assert abs(m.stat().st_mtime - written) < 1


def test_a_fresh_copy_is_left_alone_without_asking(monkeypatch, tmp_path):
    calls = _serve(monkeypatch, tmp_path, time.time())
    (tmp_path / "master.parquet").write_bytes(_parquet())
    assert state.sync_market_from_feed() is False
    assert calls == []


def test_an_older_feed_never_replaces_a_newer_copy(monkeypatch, tmp_path):
    m = tmp_path / "master.parquet"
    m.write_bytes(_parquet())
    old = time.time() - 3 * 3600
    os.utime(m, (old, old))
    calls = _serve(monkeypatch, tmp_path, old - 600)
    assert state.sync_market_from_feed() is False
    assert calls == ["stamp.json"]


def test_a_broken_download_keeps_the_good_copy(monkeypatch, tmp_path):
    m = tmp_path / "master.parquet"
    m.write_bytes(_parquet())
    old = time.time() - 3 * 3600
    os.utime(m, (old, old))
    _serve(monkeypatch, tmp_path, time.time(), data=b"not a parquet")
    assert state.sync_market_from_feed() is False
    assert pd.read_parquet(m)["10Y"].iloc[0] == 4.1


def test_no_feed_yet_changes_nothing(monkeypatch, tmp_path):
    _serve(monkeypatch, tmp_path, 0, ok=False)
    assert state.sync_market_from_feed() is False
    assert not (tmp_path / "master.parquet").exists()


def test_the_macs_own_copy_never_downloads(monkeypatch, tmp_path):
    calls = _serve(monkeypatch, tmp_path, time.time())
    monkeypatch.setenv("MACROMANV_DESK", "1")
    assert state.sync_market_from_feed() is False
    assert calls == []


def test_the_macs_copy_is_served_as_it_is_over_a_weekend(monkeypatch, tmp_path):
    _serve(monkeypatch, tmp_path, time.time() - 30 * 3600)
    assert state.sync_market_from_feed() is True
    assert state.served_from_feed() is True


def test_a_copy_older_than_four_days_is_refetched_here(monkeypatch, tmp_path):
    _serve(monkeypatch, tmp_path, time.time() - 100 * 3600)
    assert state.sync_market_from_feed() is True
    assert state.served_from_feed() is False


def test_a_copy_this_server_fetched_itself_follows_the_usual_age_rule(monkeypatch, tmp_path):
    _serve(monkeypatch, tmp_path, time.time() - 30 * 3600)
    assert state.sync_market_from_feed() is True
    m = tmp_path / "master.parquet"
    m.write_bytes(_parquet())  # this server's own fetch rewrites the file
    old = time.time() - 30 * 3600 + 60
    os.utime(m, (old, old))
    assert state.served_from_feed() is False
