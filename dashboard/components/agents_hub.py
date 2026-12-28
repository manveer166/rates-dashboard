"""The Macro M- agents inside the rates dashboard: an overview page and one page per agent.

On the Mac, next to the agents, the pages read the agents' own folders. On the deployed dashboard they
read the feed the Mac publishes to the `agents-feed` branch (see agents/feed.py). Either way the agents'
own code does the work: the Librarian's search and Shield's risk run here exactly as they do on the desk.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "agent_data"
ICONS = ROOT / "agents" / "icons"
SAMPLE_BOOK = ROOT / "agents" / "samples" / "sample_book.csv"
FEED_URL = os.environ.get("AGENTS_FEED_URL",
                          "https://raw.githubusercontent.com/manveer166/rates-dashboard/agents-feed").rstrip("/")


def _feed_token() -> str:
    """Read-only GitHub token for the feed, needed once the repo is private. It lives in the Streamlit secrets
    (or the environment) as AGENTS_FEED_TOKEN and is never written in the code."""
    try:
        tok = str(st.secrets.get("AGENTS_FEED_TOKEN", "") or "")
    except Exception:  # no secrets file at all
        tok = ""
    return (tok or os.environ.get("AGENTS_FEED_TOKEN", "")).strip()


# where the deployed dashboard keeps the published feed: the same paths the agents' code reads on the Mac
FILES = {"feed.json": DATA / "feed" / "feed.json",
         "agents/librarian/library.db": DATA / "agents" / "librarian" / "library.db",
         "history.parquet": DATA / "history.parquet"}
LOCAL = (DATA / "runs").is_dir()  # the desk's own data is here, so this is the Mac

PAGES = {"singh": ("Agent_Singh", "📝"), "librarian": ("Agent_Librarian", "📚"), "watcher": ("Agent_Watcher", "🦉"),
         "shield": ("Agent_Shield", "🛡️"), "auctioneer": ("Agent_Auctioneer", "🔨"), "pulse": ("Agent_Pulse", "💓"),
         "weekahead": ("Agent_Week_Ahead", "🗓️"), "postmortem": ("Agent_Post_mortem", "🔍")}
# what "Run now" does on the Mac: the same command the schedule runs
RUN_NOW = {"watcher": ["watcher", "check"], "librarian": ["librarian", "collect"], "auctioneer": ["auctioneer", "check"],
           "pulse": ["pulse", "check"], "weekahead": ["weekahead", "run"], "postmortem": ["postmortem", "run"]}
INTRO = {
    "singh": "The morning note: the overnight move, the screen and the day's trade ideas, written in the house voice "
             "and published only once approved.",
    "librarian": "A research library of central bank and BIS documents. Search it here; every answer it writes cites "
                 "the passage it came from.",
    "watcher": "Reads every Fed, BoE and ECB statement as it lands and shows what changed, sentence by sentence, "
               "against the one before.",
    "shield": "Upload a book and get its risk: DV01 by market and bucket, scenario P&L, and VaR from the book "
              "replayed through history. Nothing you upload is saved.",
    "auctioneer": "Grades each US Treasury note and bond auction against the last six of the same tenor and the "
                  "market close.",
    "pulse": "US and UK inflation and labour data on the day: the print, its context and the market around it.",
    "weekahead": "Two pieces a week. Sunday: the week's central bank meetings and auctions, what the front ends "
                 "price, and which open ideas carry event risk. Friday: how the week went, in yields and in the book.",
    "postmortem": "How the desk's ideas made or lost money: direction against carry and roll against costs.",
}


# ── data ─────────────────────────────────────────────────────────────────────

def _sync_files(max_age: int = 600) -> None:
    for rel, dest in FILES.items():
        if dest.exists() and time.time() - dest.stat().st_mtime < max_age:
            continue
        try:
            tok = _feed_token()
            r = requests.get(f"{FEED_URL}/{rel}", timeout=30,
                             headers={"Authorization": f"Bearer {tok}"} if tok else None)
            if r.ok and r.content:
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(dest.suffix + ".part")
                tmp.write_bytes(r.content)
                tmp.replace(dest)
        except requests.RequestException:
            pass


def _desk_module(name: str):
    """One of the agents' own modules, or None where the agents' code isn't deployed (the public dashboard
    carries the pages and the published feed, never the agents' code)."""
    import importlib
    try:
        return importlib.import_module(f"agents.{name}")
    except ImportError:
        return None


DESK_ONLY = ("This part runs on the Macro Manv desk itself, so it isn't live on the public dashboard. "
             "For a run on your own book or question, email the rates team at ratesteam@macromanv.com.")


@st.cache_data(ttl=300, show_spinner=False)
def load_feed() -> dict:
    feed = _desk_module("feed") if LOCAL else None
    if feed is not None:
        return feed.build(write=False)
    _sync_files()
    p = FILES["feed.json"]
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return {}


def agent(key: str) -> dict:
    return next((a for a in load_feed().get("agents", []) if a["key"] == key), {})


@st.cache_data(show_spinner=False)
def _icon_b64(key: str, size: int = 96) -> str:
    import base64
    p = ICONS / f"{key}_{size}.png"
    return base64.b64encode(p.read_bytes()).decode() if p.exists() else ""


def _icon(key: str, px: int) -> str:
    """The agent's icon, embedded in the page so it never depends on Streamlit's media server."""
    b64 = _icon_b64(key, 192 if px > 64 else 96)
    return (f'<img src="data:image/png;base64,{b64}" width="{px}" height="{px}" alt="" '
            f'style="border-radius:{px // 5}px">') if b64 else ""


def _link(key: str, label: str) -> str:
    """A link to an agent's page, carrying the login across like the dashboard's own menu does."""
    try:
        from dashboard.state import auth_query_string
        qs = auth_query_string()
    except Exception:
        qs = ""
    if key not in PAGES:  # an agent in the feed that has no page here (the Chartist)
        return ""
    slug, emoji = PAGES[key]
    return f'<a href="/{slug}{qs}" target="_self">{emoji} {label}</a>'


def _is_admin() -> bool:
    try:
        from dashboard.state import is_admin
        return is_admin()
    except Exception:
        return False


# ── pieces ───────────────────────────────────────────────────────────────────

def _header(key: str) -> dict:
    a = agent(key)
    c1, c2 = st.columns([1, 9])
    if _icon(key, 72):
        c1.markdown(_icon(key, 72), unsafe_allow_html=True)
    c2.title(a.get("name", f"Macro M-{key.title()}"))
    c2.caption(INTRO.get(key, ""))
    bits = [a.get("schedule", "")]
    if a.get("last_checked"):
        bits.append(f"last checked {a['last_checked']}")
    st.caption(" · ".join(b for b in bits if b))
    if LOCAL and key in RUN_NOW and _is_admin():
        if st.button("Run now", key=f"run_{key}", help="Runs the same job the schedule runs, on this Mac"):
            with st.spinner(f"Running {a.get('name', key)}…"):
                try:
                    r = subprocess.run(["bash", str(ROOT / "agents" / "deploy" / "run_agent.sh"), *RUN_NOW[key]],
                                       capture_output=True, text=True, timeout=900)
                    ok = r.returncode == 0
                except (OSError, subprocess.SubprocessError):
                    ok = False
            load_feed.clear()
            (st.success if ok else st.error)("Done." if ok else "The run failed: see agent_data/logs/agents.log")
    return a


def _no_feed() -> bool:
    if load_feed().get("agents"):
        return False
    st.info("The agents haven't published to this dashboard yet. Their output appears here once the desk's "
            "feed is switched on.")
    return True


def _md(text: str) -> str:
    """A note's own section headings, stepped down to sit under the page's headings."""
    return re.sub(r"^## ", "#### ", text, flags=re.M)


def _runs(runs: list[dict], open_first: bool = True, empty: str = "Nothing here yet.") -> None:
    if not runs:
        st.caption(empty)
        return
    for i, r in enumerate(runs):
        when = " ".join(x for x in (r["date"], r.get("time", "")) if x)
        with st.expander(f"{when} · {r['title']} · {r['status']}", expanded=open_first and i == 0):
            if r.get("substack"):
                st.markdown(f"[Read it on Substack]({r['substack']})")
            st.markdown(_md(r.get("body") or "_No tables in this run._"))


def _by_prefix(runs: list[dict], label: str, key: str) -> list[dict]:
    names = sorted({r["title"].split(":")[0] for r in runs if ":" in r["title"]})
    if not names:
        return runs
    pick = st.radio(label, ["All"] + names, horizontal=True, key=key)
    return runs if pick == "All" else [r for r in runs if r["title"].startswith(pick + ":")]


# ── pages ────────────────────────────────────────────────────────────────────

def render_overview() -> None:
    st.title("Macro M- agents")
    st.caption("Eight agents work the rates desk around the clock. Each has its own page; this is where they stand.")
    if _no_feed():
        return
    feed = load_feed()
    cols = st.columns(4)
    for i, a in enumerate(feed["agents"]):
        with cols[i % 4].container(border=True):
            st.markdown(f"{_icon(a['key'], 44)}<br><b>{a['name']}</b>", unsafe_allow_html=True)
            st.caption(a["schedule"])
            latest = a["runs"][0] if a["runs"] else None
            if latest:
                st.markdown(f"{latest['title']}  \n<small>{latest['date']} · {latest['status']}</small>",
                            unsafe_allow_html=True)
            elif a["key"] == "shield":
                st.markdown("Upload a book to run it.")
            else:
                st.markdown("No runs yet.")
            st.markdown(_link(a["key"], f"Open {a['name']}"), unsafe_allow_html=True)
    st.caption(f"Updated {feed.get('built', '')}.")


def render_agent(key: str) -> None:
    a = _header(key)
    if key == "shield":
        return _shield()
    if _no_feed():
        return
    runs = a.get("runs", [])
    if key == "singh":
        pub = [r for r in runs if r["status"] == "Published"]
        st.subheader("Published morning notes")
        _runs(pub, empty="No morning note has been published yet.")
    elif key == "librarian":
        _librarian(runs)
    elif key == "watcher":
        _runs(_by_prefix(runs, "Central bank", "watch_bank"), empty="No statements recorded yet.")
    elif key == "auctioneer":
        _auctioneer(runs)
    elif key == "pulse":
        _runs(_by_prefix(runs, "Release", "pulse_rel"), empty="No releases recorded yet.")
    else:
        _runs(runs)


def render_book() -> None:
    """The book of open ideas, as the desk's Book page shows it: where to take each trade, the stop, the target
    and exit date, and why it is on. Trades hidden from the published book are left out here too."""
    st.title("The book")
    ledger = None
    if LOCAL:
        import importlib
        try:
            ledger = importlib.import_module("agent.ledger")
        except ImportError:
            ledger = None
    if ledger is None:
        st.info("The book is kept on the Macro Manv desk and printed in every morning note. "
                "For the live version, email the rates team at ratesteam@macromanv.com.")
        return
    v = ledger.view()
    rows = [x for x in v["rows"] if not x["hidden"]]
    op, cl = [x for x in rows if x["open"]], [x for x in rows if not x["open"]]
    if not rows:
        st.info("No trades in the book yet.")
        return
    from dashboard.components import book_view as bv

    head, sw = st.columns([4, 1.3])
    with sw:
        costs = st.toggle("Include trading costs", value=True, key="book_costs",
                          help="Off shows every P&L figure, chart and E[return] before the round-trip cost of putting "
                               "each trade on and taking it off: what the book would have made with free execution.")
    head.caption(f"Every idea Singh has published, marked on the latest closes ({v.get('marked', '')}). Entry is where "
                 "to take a trade, the stop is the risk, and the target and the exit date are when it comes off. P&L "
                 f"is bp per unit of DV01, {'after' if costs else 'before'} costs. Click a trade's chart to open it.")
    o_val, o_cost = bv.totals(op, costs)
    c_val, c_cost = bv.totals(cl, costs)
    a, b, c = st.columns(3)
    a.metric("Open P&L", f"{bv.bp(o_val)}bp", f"{len(op)} open" + ("" if costs else f" · costs {o_cost:.1f}bp added back"),
             delta_color="off")
    b.metric("Closed P&L", f"{bv.bp(c_val)}bp", f"{len(cl)} closed" + ("" if costs or not cl else f" · costs {c_cost:.1f}bp added back"),
             delta_color="off")
    c.metric("Marked", v.get("marked", "") or "not yet")
    if not costs:
        net_o, _ = bv.totals(op, True)
        flips = [x["label"] for x in rows if x.get("pnl") is not None and x["pnl"] < 0 <= x["pnl"] + (x.get("tcost") or 0)]
        st.info(f"With no costs the open trades would show {bv.bp(o_val)}bp instead of {bv.bp(net_o)}bp: costs take "
                f"{o_cost:.1f}bp off the open book" + (f" and {c_cost:.1f}bp off the closed trades." if cl else ".")
                + (f" {len(flips)} trade{'s' if len(flips) != 1 else ''} would be level or in profit rather than "
                   f"losing: {', '.join(flips)}." if flips else " No trade changes from a loss to a profit."))
    st.markdown(bv.CSS, unsafe_allow_html=True)

    if op:
        st.subheader("Open")
        st.markdown(bv.table(op, costs, "open"), unsafe_allow_html=True)
        st.caption("Convexity and E[return] are bp of yield a year for the side held: expected return is carry and "
                   "roll plus convexity" + (", less round-trip costs." if costs else ", before costs."))
        st.subheader("The case for each trade")
        for x in op:
            r, w = x.get("reasons") or {}, x.get("why") or {}
            if not (r.get("risk") or w.get("text")):
                continue
            with st.expander(x["label"]):
                if w.get("url"):
                    st.markdown(f"**The note that made the case:** [{w['title']}]({w['url']}), {w['date']}")
                for lab, txt in (("Why it is on", w.get("text")), ("Risk", r.get("risk")),
                                 ("When to take it", r.get("take")), ("Take it off when", r.get("off"))):
                    if txt:
                        st.markdown(f"**{lab}:** {txt}")
    if cl:
        st.subheader("Closed")
        st.markdown(bv.table(cl, costs, "closed"), unsafe_allow_html=True)


def _librarian(runs: list[dict]) -> None:
    librarian = _desk_module("librarian")
    if librarian is None:
        st.info(DESK_ONLY)
        pub = [r for r in runs if r["status"] == "Published"]
        if pub:
            st.subheader("Published answers")
            _runs(pub, open_first=False)
        return
    st.subheader("Search the library")
    with st.form("lib_search"):
        q = st.text_input("What are you looking for?", placeholder="e.g. December hike, balance sheet run-off, wage growth")
        c1, c2 = st.columns([2, 1])
        inst = c1.selectbox("Institution", ["All", "Fed", "BoE", "ECB", "BIS"])
        k = c2.slider("Passages", 3, 20, 8)
        go = st.form_submit_button("Search")
    if go and q.strip():
        try:
            hits = librarian.search(q, k=k, institution=None if inst == "All" else inst)
        except Exception as e:  # the library hasn't arrived yet on a fresh deploy
            st.warning(f"The library isn't available right now ({type(e).__name__}).")
            hits = []
        if not hits and go:
            st.caption("Nothing in the library matches that.")
        for h in hits:
            src = f"{h['institution']} · {h['title']} · {h['published'] or 'undated'} · p.{h['page']}"
            st.markdown(f"**{src}**" + (f" · [source]({h['url']})" if h.get("url") else ""))
            st.markdown("> " + h["text"][:900].replace("\n", " ") + ("…" if len(h["text"]) > 900 else ""))
    with st.expander("What's in the library"):
        try:
            docs = librarian.docs(limit=60)
            st.dataframe(pd.DataFrame([{"Published": d["published"] or d["added"][:10], "Institution": d["institution"],
                                        "Kind": d["kind"], "Title": d["title"]} for d in docs]),
                         hide_index=True, width="stretch")
        except Exception:
            st.caption("The library isn't available right now.")
    pub = [r for r in runs if r["status"] == "Published"]
    if pub:
        st.subheader("Published answers")
        _runs(pub, open_first=False)


@st.cache_data(ttl=3600, show_spinner=False)
def _upcoming() -> list[dict]:
    auctioneer = _desk_module("auctioneer")
    if auctioneer is None:
        return []
    try:
        return auctioneer.upcoming()
    except Exception:
        return []


def _auctioneer(runs: list[dict]) -> None:
    st.subheader("Coming up")
    up = _upcoming()
    if up:
        st.dataframe(pd.DataFrame([{"Date": u["date"], "Security": u["term"], "Tenor": u["tenor"],
                                    "Reopening": "Yes" if u["reopening"] else "", "Size ($bn)": u["size_bn"]}
                                   for u in up[:12]]), hide_index=True, width="stretch")
    else:
        st.caption("TreasuryDirect has no note or bond auctions announced right now.")
    st.subheader("Results")
    _runs(runs, empty="No auctions graded yet.")


def _shield() -> None:
    shield = _desk_module("shield")
    if shield is None:
        st.subheader("Your book")
        st.info(DESK_ONLY)
        return
    st.subheader("Your book")
    st.caption("A CSV with one row per position: market (US, UK or EU), tenor (e.g. 2Y, 10Y), and either dv01 "
               "(per bp, positive = receive) or notional with side (receive or pay). An optional label names the row.")
    c1, c2 = st.columns([3, 1])
    up = c1.file_uploader("Upload the book", type=["csv"], label_visibility="collapsed")
    use_sample = c2.button("Use the sample book")
    if SAMPLE_BOOK.exists():
        c2.download_button("Download a template", SAMPLE_BOOK.read_bytes(), "book_template.csv", "text/csv")
    if use_sample:
        st.session_state["shield_book"] = SAMPLE_BOOK.read_bytes()
        st.session_state["shield_name"] = "Sample book"
    if up is not None:
        st.session_state["shield_book"] = up.getvalue()
        st.session_state["shield_name"] = Path(up.name).stem.replace("_", " ")
    book = st.session_state.get("shield_book")
    if not book:
        return
    if not LOCAL:
        _sync_files()
    with tempfile.NamedTemporaryFile(suffix=".csv") as f:
        f.write(book)
        f.flush()
        try:
            r = shield.report(f.name, st.session_state.get("shield_name", "Your book"))
        except Exception as e:
            st.error(f"Couldn't read that book: {e}")
            return
    st.subheader(r["title"])
    st.caption(r["when"])
    for part in r["sections"]:
        st.markdown(_md(part))
    st.caption(r["method"])


def render_strip() -> None:
    """A short "from the agents" block for other pages: the latest from each agent, with a link."""
    feed = load_feed()
    if not feed.get("agents"):
        return
    st.subheader("From the Macro M- agents")
    rows = [a for a in feed["agents"] if a["runs"]]
    cols = st.columns(max(1, min(4, len(rows))))
    for i, a in enumerate(rows[:8]):
        r = a["runs"][0]
        with cols[i % len(cols)]:
            st.markdown(f"**{a['name']}**  \n{r['title']}  \n<small>{r['date']} · {r['status']}</small>  \n"
                        + _link(a["key"], "Open"), unsafe_allow_html=True)
