"""The admin Users screener: one row per person who can sign in or has signed in to the dashboard.

Joins three records the dashboard already keeps:
  • data/beta_signups.json            — beta accounts (the 20 cohort slots and any sign-ups)
  • data/beta_credentials_master.csv  — which real tester holds each slot (local only, never deployed)
  • the activity log (Supabase when configured, else data/beta_activity.jsonl) — logins and page views

Pure functions, so the page stays thin and the joins are tested (tests/test_user_screener.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

BUCKETS = ["Today", "This week", "This month", "Dormant", "Never"]


def _extra(v, key: str) -> str:
    return str(v.get(key) or "") if isinstance(v, dict) else ""


def _bucket(last_seen, now: datetime) -> str:
    if last_seen is None or pd.isna(last_seen):
        return "Never"
    age = now - last_seen
    if age < timedelta(days=1):
        return "Today"
    if age < timedelta(days=7):
        return "This week"
    if age < timedelta(days=30):
        return "This month"
    return "Dormant"


def _ts(v):
    t = pd.to_datetime(v, errors="coerce", utc=True)
    return None if pd.isna(t) else t


def prepare_events(activity: pd.DataFrame) -> pd.DataFrame:
    """The activity log with a role and ip column pulled out of `extra`, newest first."""
    cols = ["ts", "user", "page", "action", "role", "ip"]
    if activity is None or activity.empty:
        return pd.DataFrame(columns=cols)
    ev = activity.copy()
    ev["ts"] = pd.to_datetime(ev["ts"], errors="coerce", utc=True)
    ev["user"] = ev["user_email"].astype(str).str.strip().str.lower()
    extra = ev["extra"] if "extra" in ev.columns else pd.Series([None] * len(ev), index=ev.index)
    ev["role"] = extra.map(lambda x: _extra(x, "role"))
    ev["ip"] = extra.map(lambda x: _extra(x, "ip"))
    ev["action"] = ev["action"].fillna("view") if "action" in ev.columns else "view"
    return ev[cols].dropna(subset=["ts"]).sort_values("ts", ascending=False).reset_index(drop=True)


def build_users(signups: list[dict], slots: pd.DataFrame | None, activity: pd.DataFrame,
                now: datetime | None = None) -> pd.DataFrame:
    now = now or datetime.now(timezone.utc)
    ev = prepare_events(activity)
    holders = {}
    if slots is not None and not slots.empty and "login_email" in slots.columns:
        for _, r in slots.iterrows():
            holders[str(r.get("login_email", "")).strip().lower()] = r
    accounts = {str(s.get("email", "")).strip().lower(): s for s in signups if s.get("email")}
    people = sorted(set(accounts) | set(ev["user"]) - {""})
    rows = []
    for who in people:
        acc = accounts.get(who, {})
        mine = ev[ev["user"] == who]
        logins = mine[mine["action"] == "login"]
        views = mine[mine["action"] == "view"]
        holder = holders.get(who)
        roles = [r for r in mine["role"] if r]
        role = roles[0] if roles else ("beta" if acc else "")
        last_login = logins["ts"].max() if len(logins) else _ts(acc.get("last_login_at"))
        last_seen = mine["ts"].max() if len(mine) else last_login
        top = views["page"].value_counts()
        rows.append({
            "user": who,
            "name": (acc.get("name") or (str(holder.get("assigned_to_real_name") or "") if holder is not None else "")).strip(),
            "held_by": (str(holder.get("assigned_to_real_email") or "").strip() if holder is not None else ""),
            "organisation": (acc.get("organisation") or (str(holder.get("organisation") or "") if holder is not None else "")).strip(),
            "role": role,
            "account": acc.get("status", "") or ("no account" if not acc else ""),
            "signed_up": _ts(acc.get("requested_at")),
            "logins": int(len(logins)),
            "last_login": last_login,
            "last_seen": last_seen,
            "activity": _bucket(last_seen, now),
            "views": int(len(views)),
            "views_7d": int((views["ts"] >= now - timedelta(days=7)).sum()),
            "pages": int(views["page"].nunique()),
            "top_page": top.index[0] if len(top) else "",
            "ips": ", ".join(sorted({i for i in mine["ip"] if i}))[:120],
        })
    cols = ["user", "name", "held_by", "organisation", "role", "account", "signed_up", "logins", "last_login",
            "last_seen", "activity", "views", "views_7d", "pages", "top_page", "ips"]
    out = pd.DataFrame(rows, columns=cols)
    if out.empty:
        return out
    order = out["activity"].map({b: i for i, b in enumerate(BUCKETS)})
    seen = pd.to_datetime(out["last_seen"], utc=True, errors="coerce").fillna(pd.Timestamp(0, tz="UTC"))
    return (out.assign(_o=order, _t=seen)
               .sort_values(["_o", "_t"], ascending=[True, False]).drop(columns=["_o", "_t"]).reset_index(drop=True))


def is_admin_row(role: str) -> bool:
    return str(role).startswith("admin")
