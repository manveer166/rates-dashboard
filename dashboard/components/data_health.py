"""The on-screen warning for feeds that have stopped, and the full feed table."""

from __future__ import annotations

import streamlit as st

from data import freshness


def render_data_health(master=None, quiet_when_ok: bool = True) -> None:
    """A warning naming every feed that is missing or has stopped, and a notice naming any that is late.
    Nothing when all feeds are arriving."""
    try:
        bad = freshness.problems(master)
        late = freshness.running_late(master)
    except Exception:  # noqa: BLE001
        return
    if bad:
        st.warning("**Some data is not arriving.** Pages that use it show the last print, with its date.\n\n"
                   + "\n".join(f"- {b}" for b in bad))
    if late:
        st.info("**Running late.** These levels are older than usual. Check the date before you use them.\n\n"
                + "\n".join(f"- {b}" for b in late))
    if not bad and not late and not quiet_when_ok:
        st.success("Every feed printed on schedule.")


def render_feed_table(master=None) -> None:
    rep = freshness.report(master)
    icon = {"on time": "🟢 on time", "late": "🟡 late", "stopped": "🔴 stopped", "missing": "🔴 missing"}
    rep["Status"] = rep["Status"].map(icon)
    st.dataframe(rep, hide_index=True, width="stretch")
