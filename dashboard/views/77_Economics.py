"""Economics (admin): The Economist's latest, as a reading list built from its free section RSS feeds.

Each entry is the headline, the feed's one-line teaser, the section and the date. The text stays on
economist.com: every headline opens there, in the browser where M is signed in. Stars and notes are
M's own, kept beside the archive (data/fetchers/economist.py).
"""

from __future__ import annotations

import hashlib
import html
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st

from dashboard.components.controls import render_sidebar_controls
from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, is_admin, password_gate
from data.fetchers import economist as ec

st.set_page_config(page_title="Economics", page_icon="📰", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Economics")

st.title("Economics")
st.caption("The Economist's latest, from its free section RSS feeds: headline, teaser and link. "
           "Each piece opens on economist.com, where you're signed in.")
if not is_admin():
    st.warning("Admin only.")
    st.stop()

st.markdown("""
<style>
.mm-ec-day {font-family: var(--mono, monospace); font-size: 0.72rem; letter-spacing: .06em; text-transform: uppercase;
            color: #7f93b5; border-bottom: 1px solid #1a2a45; padding: 14px 0 4px; margin-bottom: 4px;}
.mm-ec-meta {font-family: var(--mono, monospace); font-size: 0.68rem; color: #7f93b5; text-transform: uppercase; letter-spacing: .05em;}
.mm-ec-title a {font-size: 0.98rem; font-weight: 600; color: #e6edf7 !important; text-decoration: none;}
.mm-ec-title a:hover {text-decoration: underline;}
.mm-ec-teaser {font-size: 0.85rem; color: #a9b7cc; margin-top: 1px;}
.mm-ec-chip {display: inline-block; font-size: 0.64rem; padding: 0 5px; margin: 3px 4px 0 0; border: 1px solid #1d3152;
             border-radius: 2px; color: #8fb4e8;}
.mm-ec-chip.rates {border-color: #3a6ea5; color: #cfe2ff;}
.mm-ec-note {font-size: 0.82rem; color: #e8d9a8; border-left: 2px solid #8a7a3e; padding-left: 8px; margin-top: 4px;}
</style>
""", unsafe_allow_html=True)

# ── Data ──────────────────────────────────────────────────────────────────
top = st.columns([1, 1, 4])
if top[0].button("Refresh feeds", help="Pull every section feed now. The page also refreshes itself when the list is over 30 minutes old."):
    with st.spinner("Pulling The Economist's feeds"):
        archive = ec.refresh()
else:
    with st.spinner("Checking The Economist's feeds"):
        archive = ec.refresh_if_stale(30)

items = archive.get("items", [])
marks = ec.load_marks()
if archive.get("refreshed"):
    top[2].caption(f"Last pulled {archive['refreshed'][:16].replace('T', ' ')} UTC · {len(items):,} pieces kept · "
                   f"stored in `{ec.STORE.relative_to(ec.ROOT)}`")
if archive.get("errors"):
    st.warning("Some feeds didn't answer: " + ", ".join(f"{k} ({v})" for k, v in archive["errors"].items()))
if not items:
    st.info("No pieces yet. Press Refresh feeds.")
    st.stop()

week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
recent = [i for i in items if i.get("published", "") >= week_ago]
m = st.columns(4)
m[0].metric("Pieces this week", len(recent))
m[1].metric("Important this week", sum(map(ec.is_important, recent)))
m[2].metric("Rates-relevant this week", sum(map(ec.is_rates, recent)))
m[3].metric("Starred", sum(1 for v in marks.values() if v.get("starred")))

# ── Filters ───────────────────────────────────────────────────────────────
f = st.columns([2.2, 2.2, 2.2, 2, 1.2])
show = f[0].radio("Show", ["Important", "Rates-relevant", "Starred", "Everything"], horizontal=True,
                  help="Important: Leaders, Briefing, Finance & economics, The world this week, Indicators and By Invitation, "
                       "plus anything on rates, central banks, inflation or public finances.")
sections = sorted({i["section"] for i in items if i.get("section")}, key=ec.section_name)
pick_sections = f[1].multiselect("Sections", sections, format_func=ec.section_name, placeholder="All sections")
pick_topics = f[2].multiselect("Topics", list(ec.TOPICS), placeholder="All topics")
query = f[3].text_input("Search", placeholder="Headline or teaser")
limit = f[4].number_input("How many", min_value=10, max_value=1000, value=100, step=10)


def keep(it: dict) -> bool:
    if show == "Important" and not ec.is_important(it):
        return False
    if show == "Rates-relevant" and not ec.is_rates(it):
        return False
    if show == "Starred" and not marks.get(it["link"], {}).get("starred"):
        return False
    if pick_sections and it.get("section") not in pick_sections:
        return False
    if pick_topics and not set(pick_topics) & set(it.get("topics", [])):
        return False
    if query and query.lower() not in f"{it['title']} {it.get('teaser', '')}".lower():
        return False
    return True


try:  # pins (agent/pins.py) sit on the Mac with the desk app: a pinned piece shows on the app's Overview, under Pinned.
    from agent import pins as _pins  # the copy online has no agent package, so no pin box there
    pinned = {p["key"] for p in _pins.load()}
except Exception:
    _pins, pinned = None, set()


def _set_pin(it: dict, key: str) -> None:
    pk = "article:" + it["link"]
    if st.session_state.get(key):
        _pins.add(json.dumps({"key": pk, "kind": "article", "title": it["title"],
                              "sub": "The Economist · " + ec.section_name(it.get("section", "")), "open": {"url": it["link"]}}))
    else:
        _pins.remove(pk)


view = [i for i in items if keep(i)][: int(limit)]
st.caption(f"{len(view)} shown, newest first." + (" The first box stars a piece; the second pins it to the Overview "
                                                   "in the Macro Manv app." if _pins else ""))
if not view:
    st.info("Nothing matches those filters.")
    st.stop()


def _key(link: str) -> str:
    return hashlib.md5(link.encode()).hexdigest()[:12]


def _set_star(link: str, key: str) -> None:
    cur = ec.load_marks()
    entry = cur.get(link, {})
    entry["starred"] = bool(st.session_state.get(key))
    if entry["starred"]:
        entry.setdefault("starred_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    cur[link] = entry
    ec.save_marks(cur)


# ── Views ─────────────────────────────────────────────────────────────────
tab_list, tab_table = st.tabs(["Reading list", "Table (stars and notes)"])

with tab_list:
    day = None
    for it in view:
        d = (it.get("published") or it.get("first_seen", ""))[:10]
        if d != day:
            day = d
            try:
                label = datetime.fromisoformat(d).strftime("%A %d %B %Y")
            except ValueError:
                label = d or "Undated"
            st.markdown(f'<div class="mm-ec-day">{label}</div>', unsafe_allow_html=True)
        mark = marks.get(it["link"], {})
        k = "ec_star_" + _key(it["link"])
        c = st.columns([0.05, 0.05, 0.9] if _pins else [0.05, 0.95], vertical_alignment="top")
        c[0].checkbox("Star", value=bool(mark.get("starred")), key=k, label_visibility="collapsed",
                      on_change=_set_star, args=(it["link"], k), help="Star it to keep it on the Starred list")
        if _pins:
            kp = "ec_pin_" + _key(it["link"])
            c[1].checkbox("Pin", value=("article:" + it["link"]) in pinned, key=kp, label_visibility="collapsed",
                          on_change=_set_pin, args=(it, kp), help="Pin it to the Overview in the Macro Manv app")
        chips = "".join(f'<span class="mm-ec-chip{" rates" if t in ec.RATES_TOPICS else ""}">{html.escape(t)}</span>'
                        for t in it.get("topics", []))
        note = f'<div class="mm-ec-note">{html.escape(mark["note"])}</div>' if mark.get("note") else ""
        teaser = f'<div class="mm-ec-teaser">{html.escape(it["teaser"])}</div>' if it.get("teaser") else ""
        c[-1].markdown(
            f'<div class="mm-ec-meta">{html.escape(ec.section_name(it.get("section", "")))}</div>'
            f'<div class="mm-ec-title"><a href="{html.escape(it["link"])}" target="_blank">{html.escape(it["title"])}</a></div>'
            f'{teaser}<div>{chips}</div>{note}',
            unsafe_allow_html=True)

with tab_table:
    df = pd.DataFrame([{
        "Star": bool(marks.get(it["link"], {}).get("starred")),
        "Date": (it.get("published") or "")[:10],
        "Section": ec.section_name(it.get("section", "")),
        "Headline": it["title"],
        "Teaser": it.get("teaser", ""),
        "Topics": ", ".join(it.get("topics", [])),
        "Note": marks.get(it["link"], {}).get("note", ""),
        "Link": it["link"],
    } for it in view])
    edited = st.data_editor(
        df, hide_index=True, width="stretch", height=min(36 * (len(df) + 1) + 4, 720), key="ec_table",
        disabled=["Date", "Section", "Headline", "Teaser", "Topics", "Link"],
        column_config={
            "Star": st.column_config.CheckboxColumn("★", width="small"),
            "Headline": st.column_config.TextColumn(width="large"),
            "Teaser": st.column_config.TextColumn(width="large"),
            "Note": st.column_config.TextColumn("Note", help="Your own note on the piece", width="medium"),
            "Link": st.column_config.LinkColumn("Open", display_text="economist.com ↗", width="small"),
        })
    changed = edited[(edited["Star"] != df["Star"]) | (edited["Note"].fillna("") != df["Note"].fillna(""))]
    if len(changed):
        cur = ec.load_marks()
        for _, row in changed.iterrows():
            entry = cur.get(row["Link"], {})
            entry["starred"] = bool(row["Star"])
            entry["note"] = str(row["Note"] or "").strip()
            if entry["starred"]:
                entry.setdefault("starred_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
            cur[row["Link"]] = entry
        ec.save_marks(cur)
        st.toast(f"Saved {len(changed)} change{'s' if len(changed) != 1 else ''}")
