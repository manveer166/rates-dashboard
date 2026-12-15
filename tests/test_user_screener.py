"""The admin Users screener's joins: accounts, slot holders and the activity log into one row per person."""

from datetime import datetime, timezone

import pandas as pd

from dashboard.components.user_screener import build_users, is_admin_row, prepare_events

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
SIGNUPS = [
    {"email": "beta01@macromanv.com", "name": "", "status": "approved", "requested_at": "2026-05-15T10:00:00Z"},
    {"email": "beta02@macromanv.com", "name": "", "status": "approved", "requested_at": "2026-05-15T10:00:00Z",
     "last_login_at": "2026-11-01T09:00:00Z"},
]
SLOTS = pd.DataFrame([{"login_email": "beta01@macromanv.com", "assigned_to_real_name": "Ada Tester",
                       "assigned_to_real_email": "ada@example.com", "organisation": "Fund A"}])
ACT = pd.DataFrame([
    {"ts": "2026-12-10T09:00:00Z", "user_email": "beta01@macromanv.com", "page": "Login", "action": "login",
     "extra": {"role": "beta", "ip": "1.2.3.4"}},
    {"ts": "2026-12-10T09:01:00Z", "user_email": "beta01@macromanv.com", "page": "Yield Curve", "action": "view",
     "extra": {"role": "beta"}},
    {"ts": "2026-12-10T09:05:00Z", "user_email": "beta01@macromanv.com", "page": "Yield Curve", "action": "view"},
    {"ts": "2026-12-04T12:00:00Z", "user_email": "Jo", "page": "Login", "action": "login",
     "extra": {"role": "viewer", "ip": "5.6.7.8"}},
    {"ts": "2026-12-04T12:01:00Z", "user_email": "jo", "page": "Spreads", "action": "view", "extra": {"role": "viewer"}},
    {"ts": "2026-12-10T08:00:00Z", "user_email": "manveer", "page": "Login", "action": "login",
     "extra": {"role": "admin", "ip": "9.9.9.9"}},
])


def test_one_row_per_person_with_slot_holder_and_counts():
    u = build_users(SIGNUPS, SLOTS, ACT, NOW).set_index("user")
    assert set(u.index) == {"beta01@macromanv.com", "beta02@macromanv.com", "jo", "manveer"}
    b1 = u.loc["beta01@macromanv.com"]
    assert (b1["name"], b1["held_by"], b1["organisation"]) == ("Ada Tester", "ada@example.com", "Fund A")
    assert (b1["logins"], b1["views"], b1["pages"], b1["top_page"], b1["activity"]) == (1, 2, 1, "Yield Curve", "Today")
    assert b1["role"] == "beta" and b1["ips"] == "1.2.3.4"
    jo = u.loc["jo"]
    assert (jo["role"], jo["account"], jo["activity"], jo["views_7d"]) == ("viewer", "no account", "This week", 1)


def test_people_who_never_came_in_and_old_logins():
    u = build_users(SIGNUPS, SLOTS, ACT, NOW).set_index("user")
    b2 = u.loc["beta02@macromanv.com"]
    assert b2["logins"] == 0 and b2["activity"] == "Dormant"  # last login 1 Nov, from the account record
    assert build_users([{"email": "x@y.z", "status": "pending"}], None, pd.DataFrame(), NOW).iloc[0]["activity"] == "Never"


def test_admin_rows_can_be_hidden_and_order_is_most_recent_first():
    u = build_users(SIGNUPS, SLOTS, ACT, NOW)
    assert list(u["activity"])[:2] == ["Today", "Today"]
    assert u[u["role"].map(is_admin_row)]["user"].tolist() == ["manveer"]
    ev = prepare_events(ACT)
    assert ev.iloc[0]["page"] == "Yield Curve" and "role" in ev.columns


def test_empty_log():
    assert build_users([], None, pd.DataFrame(), NOW).empty
    assert prepare_events(pd.DataFrame()).empty
