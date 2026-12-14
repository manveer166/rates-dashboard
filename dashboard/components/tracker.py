"""Pointer tracking: where signed-in testers click and move the mouse on the dashboard.

A small component (tracker_frontend/index.html) listens on the page for clicks and mouse movement and hands them to
Python in batches. They are stored beside the page views (beta_users.log_tracking) and read back on the /Tracker
page, which is admin only.

Recorded: a click's position, what kind of thing was clicked and its label; the mouse position a few times a
second; how far the page was scrolled. Never recorded: anything typed, a field's contents, key presses.

Who: the people whose page views are already logged, that is signed-in beta users and not the admin
(set TRACKER_INCLUDE_ADMIN = "true" to include the admin while testing).
Off switch: TRACKER_ENABLED = "false", in the Streamlit secrets or the environment.
Notice: if dashboard/tracker_notice.md exists and has text, tracked users see it under the navigation. The wording
is the publisher's to write; this module ships with no notice text of its own.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

FLUSH_SECONDS = 15
MAX_CLICKS, MAX_POINTS = 40, 160
NOTICE_PATH = Path(__file__).parent.parent / "tracker_notice.md"

_component = components.declare_component("mm_tracker", path=str(Path(__file__).parent / "tracker_frontend"))

# the component is a frame with nothing to show: take its box out of the page's flow
_HIDE = """<style>
div[data-testid="stElementContainer"]:has(iframe[title*="mm_tracker"]),
div.element-container:has(iframe[title*="mm_tracker"]) {position: absolute !important; width: 0 !important; height: 0 !important; overflow: hidden !important; margin: 0 !important; padding: 0 !important}
</style>"""


def _setting(key: str, default: str = "") -> str:
    try:
        v = st.secrets.get(key, None)
        if v is not None:
            return str(v)
    except Exception:
        pass
    return os.environ.get(key, default)


def _on(key: str, default: bool) -> bool:
    v = _setting(key, "").strip().lower()
    return default if not v else v not in ("false", "0", "off", "no")


def enabled() -> bool:
    return _on("TRACKER_ENABLED", True)


def notice_text() -> str:
    try:
        return NOTICE_PATH.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _frac(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(min(1.0, max(0.0, f)), 4) if f == f else None


def _text(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def clean(batch: dict, page: str = "") -> list[dict]:
    """A batch from the browser, cut down to what is kept: one "click" event per click and one "pointer" event for
    the mouse trail. Anything malformed is dropped; sizes are capped; text is trimmed."""
    if not isinstance(batch, dict):
        return []
    out = []
    try:
        w, h = int(batch.get("w") or 0), int(batch.get("h") or 0)
    except (TypeError, ValueError):
        w = h = 0
    for c in (batch.get("clicks") or [])[:MAX_CLICKS]:
        if not isinstance(c, dict):
            continue
        x, y = _frac(c.get("x")), _frac(c.get("y"))
        if x is None or y is None:
            continue
        out.append({"action": "click", "page": _text(c.get("page") or batch.get("page") or page, 80),
                    "extra": {"x": x, "y": y, "w": w, "h": h, "sy": _frac(c.get("sy")) or 0.0, "t": c.get("t") if isinstance(c.get("t"), (int, float)) else None,
                              "tag": _text(c.get("tag"), 20).lower(), "label": _text(c.get("label"), 80), "tid": _text(c.get("tid"), 60),
                              "href": _text(c.get("href"), 120)}})
    pts = []
    for p in (batch.get("pts") or [])[:MAX_POINTS]:
        if isinstance(p, (list, tuple)) and len(p) == 3:
            x, y = _frac(p[1]), _frac(p[2])
            if x is not None and y is not None and isinstance(p[0], (int, float)):
                pts.append([int(p[0]), round(x, 3), round(y, 3)])
    if len(pts) >= 2:          # one position is not a trail
        out.append({"action": "pointer", "page": _text(batch.get("page") or page, 80),
                    "extra": {"w": w, "h": h, "t0": batch.get("t0") if isinstance(batch.get("t0"), (int, float)) else None,
                              "sc": _frac(batch.get("sc")) or 0.0, "n": len(pts), "pts": pts}})
    return out


@st.fragment
def _collect(who: str, page: str) -> None:
    """The component, in a fragment of its own: a batch arriving reruns this and nothing else on the page."""
    st.markdown(_HIDE, unsafe_allow_html=True)
    batch = _component(page=page, every=FLUSH_SECONDS, key="mm_tracker", default=None)
    if isinstance(batch, dict) and batch.get("id") and batch["id"] != st.session_state.get("_mm_tracker_seen"):
        st.session_state["_mm_tracker_seen"] = batch["id"]
        from dashboard.components.beta_users import log_tracking
        log_tracking(who, page, clean(batch, page))


def track(page: str) -> None:
    """Call once per page render (the header does). Does nothing for anonymous sessions or when switched off."""
    if not enabled():
        return
    who = st.session_state.get("site_user_email") or st.session_state.get("site_user")
    if not who:
        return
    if st.session_state.get("site_admin") and not _on("TRACKER_INCLUDE_ADMIN", False):
        return
    note = notice_text()
    if note:
        st.caption(note)
    _collect(str(who), str(page))


# ── reading it back, for the /Tracker page ──────────────────────────────────

def frames(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(clicks, mouse samples) from the stored events. Clicks: one row each. Samples: one row per recorded position,
    with the batch it came from (`trail`) and its time."""
    cc = ["ts", "user_email", "page", "x", "y", "w", "h", "sy", "tag", "label", "tid", "href"]
    mc = ["ts", "user_email", "page", "x", "y", "trail", "ms"]
    if df is None or df.empty:
        return pd.DataFrame(columns=cc), pd.DataFrame(columns=mc)
    clicks, moves = [], []
    for i, r in enumerate(df.itertuples(index=False)):
        e = r.extra if isinstance(r.extra, dict) else {}
        if r.action == "click":
            ts = pd.to_datetime(e["t"], unit="ms", utc=True) if isinstance(e.get("t"), (int, float)) else r.ts
            clicks.append({"ts": ts, "user_email": r.user_email, "page": r.page, **{k: e.get(k) for k in cc[3:]}})
        elif r.action == "pointer":
            t0 = pd.to_datetime(e["t0"], unit="ms", utc=True) if isinstance(e.get("t0"), (int, float)) else r.ts
            for p in e.get("pts") or []:
                if isinstance(p, (list, tuple)) and len(p) == 3:
                    moves.append({"ts": t0 + pd.Timedelta(milliseconds=int(p[0])), "user_email": r.user_email, "page": r.page,
                                  "x": p[1], "y": p[2], "trail": i, "ms": int(p[0])})
    c = pd.DataFrame(clicks, columns=cc)
    m = pd.DataFrame(moves, columns=mc)
    for d in (c, m):
        if not d.empty:
            d["ts"] = pd.to_datetime(d["ts"], utc=True, errors="coerce")
    return c.sort_values("ts", ascending=False).reset_index(drop=True), m.sort_values("ts").reset_index(drop=True)


def most_clicked(clicks: pd.DataFrame, top: int = 30) -> pd.DataFrame:
    """What gets clicked most: page, what it is, how many clicks and by how many testers."""
    if clicks.empty:
        return pd.DataFrame(columns=["Page", "Clicked", "Kind", "Clicks", "Testers"])
    d = clicks.assign(what=clicks["label"].where(clicks["label"].astype(str).str.len() > 0, clicks["tid"]).replace("", "(unlabelled)"))
    g = (d.groupby(["page", "what", "tag"], dropna=False)
          .agg(Clicks=("x", "size"), Testers=("user_email", "nunique")).reset_index()
          .sort_values(["Clicks", "Testers"], ascending=False).head(top))
    return g.rename(columns={"page": "Page", "what": "Clicked", "tag": "Kind"}).reset_index(drop=True)
