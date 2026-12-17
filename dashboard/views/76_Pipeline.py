"""Pipeline (admin): every piece due over the next six weeks, who writes it, how it goes out, and whether it has.

Built on the Mac by agents/pipeline.py from the central bank calendar, the open book and the agents' runs.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st

from dashboard.components.controls import render_sidebar_controls
from dashboard.components.header import render_page_header
from dashboard.state import init_session_state, is_admin, password_gate

st.set_page_config(page_title="Pipeline", page_icon="🗓️", layout="wide")
password_gate()
init_session_state()
render_sidebar_controls()
render_page_header(current="Pipeline")

st.title("🗓️ Pipeline")
st.caption("What goes out over the next six weeks, built from the central bank calendar, the open book and what the agents have written.")
if not is_admin():
    st.warning("Admin only.")
    st.stop()

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "agent_data" / "pipeline" / "pipeline.json"
PY = ROOT / ".venv-agent" / "bin" / "python"
on_mac = PY.exists() and (ROOT / "agents" / "pipeline.py").exists()

if on_mac and st.button("Rebuild now"):
    r = subprocess.run([str(PY), "-m", "agents.pipeline", "build"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    st.toast((r.stdout or r.stderr).strip()[-200:] or "Rebuilt")
if not FILE.exists():
    st.info("The pipeline is built on the Mac that runs the agents. Open this page in the Macro Manv app." if not on_mac
            else "No pipeline yet. Press Rebuild now.")
    st.stop()

p = json.loads(FILE.read_text())
items = pd.DataFrame(p["items"])
today = date.today().isoformat()
st.caption(f"Built {p['built'].replace('T', ' ')}. It rebuilds after every agent run.")

if p.get("blocked"):
    st.error("**Written but never sent.** These notes failed a check and nobody picked them up:\n\n"
             + "\n".join(f"- {r['when'][:10]} · {r['agent']} · {r['title']}" for r in p["blocked"]))

c = st.columns(5)
count = lambda s: int((items["status"] == s).sum())  # noqa: E731
c[0].metric("Due today", count("due today"))
c[1].metric("Waiting for you", count("waiting for you"))
c[2].metric("Planned", count("planned"))
c[3].metric("Published, last 7 days", count("published"))
c[4].metric("Missed, last 7 days", count("missed"))

ICON = {"published": "🟢 published", "waiting for you": "🟡 waiting for you", "due today": "🔵 due today", "planned": "⚪ planned",
        "missed": "🔴 missed", "blocked": "🔴 blocked"}


def _table(df: pd.DataFrame):
    if df.empty:
        st.caption("Nothing.")
        return
    out = pd.DataFrame({"Date": pd.to_datetime(df["date"]).dt.strftime("%a %d %b"), "Time": df["time"], "Piece": df["kind"], "Title": df["title"],
                        "Owner": df["owner"], "For": df["audience"], "Goes out by": df["channel"], "Status": df["status"].map(lambda s: ICON.get(s, s)),
                        "Book exposure": df["exposure"].map(lambda e: f"{len(e)} ideas" if e else ""), "Why": df["why"], "Already written": df["matched"]})
    st.dataframe(out, hide_index=True, width="stretch", height=min(38 * (len(out) + 1) + 4, 640))


st.subheader("Today")
_table(items[items["date"] == today])
todays = [it for it in p["items"] if it["date"] == today and it.get("scenarios")]
for it in todays:
    st.caption(f"{it['title']}: " + " · ".join(it["scenarios"]))

st.subheader("Next six weeks")
kinds = st.multiselect("Show", sorted(items["kind"].unique()), default=sorted(items["kind"].unique()))
_table(items[(items["date"] > today) & items["kind"].isin(kinds)])

st.subheader("Last seven days")
_table(items[items["date"] < today])

a, b = st.columns(2)
with a:
    st.subheader("What the crowd thinks")
    if p.get("sentiment"):
        st.dataframe(pd.DataFrame([{"Instrument": s["instrument"], "Lean": s["lean"], f"{s['plus_means']}".title(): s["for"],
                                    f"{s['minus_means']}".title(): s["against"], "Week": s["week"]} for s in p["sentiment"]]), hide_index=True, width="stretch")
        st.caption("From the Consensus agent: one vote a holder, read from the newsletters you file. An instrument needs three holders to count.")
    else:
        st.caption("The Consensus agent has no instrument with enough holders this week.")
with b:
    st.subheader("The open book")
    st.dataframe(pd.DataFrame(p.get("book", []))[["headline", "market", "opened", "pnl_bp"]].rename(
        columns={"headline": "Idea", "market": "Market", "opened": "Opened", "pnl_bp": "P&L (bp)"}), hide_index=True, width="stretch")

st.subheader("Packs")
for label, key, how in (("Podcast source pack for this week", "podcast_pack",
                         "Upload this file to NotebookLM as the only source, generate the Audio Overview, and post the audio to Substack. The brief for the hosts is at the top of the file."),
                        ("Monthly letter: hits and misses", "monthly_pack",
                         "The month's numbers from the ledger with gaps marked for your words. It goes out on the first business day of the month.")):
    f = Path(p.get(key, ""))
    if f.exists():
        st.download_button(f"Download: {label}", f.read_text(), file_name=f.name, mime="text/markdown", key=key)
        st.caption(how)
