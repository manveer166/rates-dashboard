"""Personal alerts: each signed-in user sets their own levels and sees them fire inside the dashboard.

An alert is a structure typed the same way as in the desk monitor ("2s10s", "uk 5y", "10y swap spread") and a
condition on it: the level above or below a number, the one-year z-score beyond a number, or a daily move
bigger than so many basis points. Alerts are checked against the latest data every time a page that shows
them loads, so there is nothing to schedule. A fired alert stays lit until the condition stops holding.

Stored in data/user_alerts.json, keyed by the user's sign-in email (or name on the desk app).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from fixed_income import structures as S

STORE = Path(__file__).parent.parent.parent / "data" / "user_alerts.json"
CONDITIONS = {
    "above": "Level rises above",
    "below": "Level falls below",
    "z_above": "1y z-score above",
    "z_below": "1y z-score below",
    "move": "Daily move bigger than (bp)",
}


def user_key() -> str:
    return (st.session_state.get("site_user_email") or st.session_state.get("site_user") or "guest").strip().lower()


def _load() -> dict:
    try:
        return json.loads(STORE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, indent=1, default=str))


def list_alerts(user: str | None = None) -> list[dict]:
    return _load().get(user or user_key(), [])


def add(text: str, condition: str, value: float, note: str = "", user: str | None = None) -> dict | None:
    s = S.parse(text)
    if s is None or condition not in CONDITIONS:
        return None
    data = _load()
    row = {"id": uuid.uuid4().hex[:10], "text": text.strip(), "label": s.label, "unit": s.unit, "condition": condition,
           "value": float(value), "note": note.strip(), "created": datetime.now().isoformat(timespec="minutes")}
    data.setdefault(user or user_key(), []).append(row)
    _save(data)
    return row


def remove(alert_id: str, user: str | None = None) -> None:
    data = _load()
    u = user or user_key()
    data[u] = [a for a in data.get(u, []) if a["id"] != alert_id]
    _save(data)


def describe(a: dict) -> str:
    unit = "%" if a["condition"] in ("above", "below") and a.get("unit") == "%" else ("bp" if a["condition"] in ("above", "below", "move") else "")
    return f"{a['label']}: {CONDITIONS[a['condition']].lower()} {a['value']:g}{unit}"


def evaluate(df: pd.DataFrame, user: str | None = None) -> list[dict]:
    """Every alert of the user with its current reading and whether it is firing."""
    out = []
    for a in list_alerts(user):
        s = S.parse(a["text"])
        st_ = S.stats(S.series(df, s), s.unit) if s is not None else {}
        if not st_:
            out.append({**a, "firing": False, "reading": None, "why": "no data for this structure"})
            continue
        c, v = a["condition"], a["value"]
        reading = {"above": st_["level"], "below": st_["level"], "z_above": st_["z1y"], "z_below": st_["z1y"], "move": abs(st_["d1"])}[c]
        firing = bool(pd.notna(reading) and (reading > v if c in ("above", "z_above", "move") else reading < v))
        out.append({**a, "firing": firing, "reading": reading, "level": st_["level"], "d1": st_["d1"], "z1y": st_["z1y"],
                    "as_of": st_["as_of"].strftime("%d %b")})
    return out


def render_fired(df: pd.DataFrame) -> int:
    """Show the user's firing alerts as a block at the top of a page. Returns how many are firing."""
    try:
        fired = [a for a in evaluate(df) if a["firing"]]
    except Exception:  # noqa: BLE001
        return 0
    if fired:
        lines = []
        for a in fired:
            lvl = f"{a['level']:.3f}%" if a.get("unit") == "%" else f"{a['level']:+.1f}bp"
            note = f" ({a['note']})" if a.get("note") else ""
            lines.append(f"- **{describe(a)}**. Now {lvl}, {a['d1']:+.1f}bp on the day, z {a['z1y']:+.2f}, as of {a['as_of']}.{note}")
        st.error("🔔 **Your alerts**\n\n" + "\n".join(lines))
    return len(fired)
