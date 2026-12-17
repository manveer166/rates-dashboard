"""Once the repo is private, the live dashboard reads the agents' feed with a read-only token from its secrets.
Made-up token values only."""

from dashboard.components import agents_hub as hub


class _Resp:
    ok, content = False, b""


def _calls(monkeypatch, tmp_path, token):
    seen = []
    monkeypatch.setattr(hub, "FILES", {"feed.json": tmp_path / "feed.json"})
    monkeypatch.setattr(hub.requests, "get", lambda url, timeout, headers=None: seen.append(headers) or _Resp())
    if token:
        monkeypatch.setenv("AGENTS_FEED_TOKEN", token)
    else:
        monkeypatch.delenv("AGENTS_FEED_TOKEN", raising=False)
    hub._sync_files()
    return seen


def test_token_is_sent_when_set(monkeypatch, tmp_path):
    assert _calls(monkeypatch, tmp_path, "made-up-token") == [{"Authorization": "Bearer made-up-token"}]


def test_no_token_no_header(monkeypatch, tmp_path):
    assert _calls(monkeypatch, tmp_path, "") == [None]
