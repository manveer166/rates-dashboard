"""Page 54 — Users (admin only).

Everyone who can sign in to the dashboard, or has: beta accounts, viewers, page-password and
email-access readers. Who they are, when they last came in, how often, and what they read.
The page is hidden from the menus for everyone else and refuses anyone who isn't the admin.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st

from dashboard.components.controls import render_sidebar_controls
from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, password_gate, is_admin

st.set_page_config(page_title="Users", page_icon="👥", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Users")

if not is_admin():
    st.error("This page is for the admin only.")
    st.stop()

from dashboard.components.beta_users import list_signups, load_activity_df  # noqa: E402
from dashboard.components.user_screener import BUCKETS, build_users, is_admin_row, prepare_events  # noqa: E402

st.title("👥 Users")
st.caption("Everyone who signs in to the dashboard and what they use. Only you can see this page.")

try:
    from dashboard.components.beta_credentials import slot_status
    slots = slot_status()
except Exception:
    slots = pd.DataFrame()
try:
    from dashboard.components.supabase_client import supabase_configured
    persistent = bool(supabase_configured())
except Exception:
    persistent = False

activity = load_activity_df()
now = datetime.now(timezone.utc)
users = build_users(list_signups(), slots, activity, now)
events = prepare_events(activity)

show_admin = st.toggle("Include my own admin sign-ins", value=False)
if not show_admin:
    if not users.empty:
        users = users[~users["role"].map(is_admin_row).astype(bool)]
    if not events.empty:
        events = events[~events["role"].map(is_admin_row).astype(bool)]

if persistent:
    st.caption("Activity comes from Supabase, so it covers every sign-in since logging began.")
else:
    st.info("Activity here comes from this server's own log. On the public app that log is cleared whenever the app "
            "restarts (every deploy, and when it sleeps), so older visits drop off. To keep every visit, add "
            "SUPABASE_URL and SUPABASE_SERVICE_KEY to the app's Streamlit secrets (see SUPABASE_SETUP.md).")

# ── Headline numbers ────────────────────────────────────────────────────
week = now - timedelta(days=7)
ev_week = events[events["ts"] >= week] if not events.empty else events
k = st.columns(6)
k[0].metric("People", len(users))
k[1].metric("Active today", int((users["activity"] == "Today").sum()) if not users.empty else 0)
k[2].metric("Active 7 days", int(users["activity"].isin(["Today", "This week"]).sum()) if not users.empty else 0)
k[3].metric("Never signed in", int((users["activity"] == "Never").sum()) if not users.empty else 0)
k[4].metric("Logins, 7 days", int((ev_week["action"] == "login").sum()) if not ev_week.empty else 0)
k[5].metric("Views, 7 days", int((ev_week["action"] == "view").sum()) if not ev_week.empty else 0)

if users.empty:
    st.info("Nobody has signed up or signed in yet.")
    st.stop()

# ── Screener ────────────────────────────────────────────────────────────
f = st.columns([2.2, 1.3, 1.3, 1.3])
q = f[0].text_input("Search", placeholder="Name, email, organisation or page")
roles = sorted(r for r in users["role"].unique() if r)
pick_roles = f[1].multiselect("Role", roles)
pick_act = f[2].multiselect("Last active", BUCKETS)
accounts = sorted(a for a in users["account"].unique() if a)
pick_acc = f[3].multiselect("Account", accounts)

view = users
if q:
    ql = q.strip().lower()
    hay = view[["user", "name", "held_by", "organisation", "top_page"]].astype(str).apply(" ".join, axis=1).str.lower()
    view = view[hay.str.contains(ql, regex=False)]
if pick_roles:
    view = view[view["role"].isin(pick_roles)]
if pick_act:
    view = view[view["activity"].isin(pick_act)]
if pick_acc:
    view = view[view["account"].isin(pick_acc)]

show = view.copy()
for c in ("signed_up", "last_login", "last_seen"):
    show[c] = pd.to_datetime(show[c], utc=True, errors="coerce").dt.tz_convert("Europe/London").dt.tz_localize(None)
st.caption(f"{len(view)} of {len(users)} people")
st.dataframe(
    show, hide_index=True, width="stretch",
    column_config={
        "user": st.column_config.TextColumn("Signs in as", width="medium"),
        "name": "Name", "held_by": st.column_config.TextColumn("Slot held by", help="The real tester a cohort slot is assigned to"),
        "organisation": "Organisation", "role": "Role", "account": "Account",
        "signed_up": st.column_config.DatetimeColumn("Signed up", format="D MMM YYYY"),
        "logins": st.column_config.NumberColumn("Logins"),
        "last_login": st.column_config.DatetimeColumn("Last login", format="D MMM, HH:mm"),
        "last_seen": st.column_config.DatetimeColumn("Last seen", format="D MMM, HH:mm"),
        "activity": "Last active", "views": st.column_config.NumberColumn("Page views"),
        "views_7d": st.column_config.NumberColumn("Views, 7 days"), "pages": st.column_config.NumberColumn("Pages used"),
        "top_page": "Most used page", "ips": st.column_config.TextColumn("IP addresses", width="small"),
    })
st.download_button("Download this list (CSV)", show.to_csv(index=False).encode(), "macro_manv_users.csv", "text/csv")

# ── One person ──────────────────────────────────────────────────────────
st.subheader("One person")
who = st.selectbox("Pick someone", view["user"].tolist(),
                   format_func=lambda u: (f"{u} · {view.set_index('user').at[u, 'name']}"
                                          if view.set_index("user").at[u, "name"] else u))
if who:
    mine = events[events["user"] == who] if not events.empty else events
    row = users.set_index("user").loc[who]
    m = st.columns(4)
    m[0].metric("Logins", int(row["logins"]))
    m[1].metric("Page views", int(row["views"]))
    m[2].metric("Pages used", int(row["pages"]))
    m[3].metric("Last active", row["activity"])
    if mine.empty:
        st.caption("No sign-ins or page views recorded for this person yet.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            st.caption("Pages they read most")
            st.bar_chart(mine[mine["action"] == "view"]["page"].value_counts().head(12), horizontal=True)
        with c2:
            st.caption("Page views per day, last 30 days")
            daily = (mine[(mine["action"] == "view") & (mine["ts"] >= now - timedelta(days=30))]
                     .assign(day=lambda d: d["ts"].dt.tz_convert("Europe/London").dt.date)
                     .groupby("day").size())
            idx = pd.date_range((now - timedelta(days=29)).date(), now.date(), freq="D").date
            st.bar_chart(daily.reindex(idx, fill_value=0))
        recent = mine.head(50).copy()
        recent["when"] = recent["ts"].dt.tz_convert("Europe/London").dt.strftime("%d %b %H:%M")
        st.dataframe(recent[["when", "action", "page", "role", "ip"]], hide_index=True, width="stretch")

# ── Everyone, over time ─────────────────────────────────────────────────
if not events.empty:
    st.subheader("Visits across the dashboard")
    last30 = events[events["ts"] >= now - timedelta(days=30)]
    people = (last30.assign(day=lambda d: d["ts"].dt.tz_convert("Europe/London").dt.date)
              .groupby("day")["user"].nunique())
    idx = pd.date_range((now - timedelta(days=29)).date(), now.date(), freq="D").date
    st.caption("People active per day, last 30 days")
    st.bar_chart(people.reindex(idx, fill_value=0))
