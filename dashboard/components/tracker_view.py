"""The /Tracker page's contents: where signed-in testers click and where the mouse goes.

Kept apart from the page file so it can be drawn and tested without the dashboard's login and navigation.
Reads dashboard.components.beta_users.load_tracking_df() and draws with Plotly.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.components import tracker
from dashboard.components.beta_users import load_tracking_df

PERIODS = {1: "Last 24 hours", 7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days"}
SAMPLE_SECONDS = 0.2          # the mouse is sampled at most this often while it moves


def _palette() -> dict:
    """One hue for magnitude, stepped for the surface it sits on: dark to bright on a dark theme, pale to deep on a light one."""
    dark = (st.get_option("theme.base") or "light") == "dark"
    if dark:
        return {"scale": [[0.0, "rgba(46,107,184,0)"], [0.001, "#1D3F70"], [0.35, "#2E6BB8"], [0.7, "#5FA2EE"], [1.0, "#D6E9FF"]],
                "mark": "#F2B544", "line": "#5FA2EE", "ink": "#E8ECF3", "muted": "#9AA6B8", "grid": "rgba(255,255,255,0.10)"}
    return {"scale": [[0.0, "rgba(30,58,110,0)"], [0.001, "#D6E4F5"], [0.35, "#86AEDD"], [0.7, "#3F74B8"], [1.0, "#17325F"]],
            "mark": "#B3541E", "line": "#1E3A6E", "ink": "#14202E", "muted": "#5B6472", "grid": "rgba(20,32,46,0.10)"}


def _window(fig: go.Figure, title: str, pal: dict, height: int = 460) -> go.Figure:
    """Axes for a picture of the browser window: 0 to 1 across, 0 at the top to 1 at the bottom."""
    fig.update_layout(title=dict(text=title, font=dict(size=15, color=pal["ink"])), height=height, margin=dict(l=10, r=10, t=48, b=36),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", showlegend=False,
                      xaxis=dict(range=[0, 1], title=dict(text="Left to right of the window", font=dict(color=pal["muted"], size=12)),
                                 tickformat=".0%", gridcolor=pal["grid"], zeroline=False, tickfont=dict(color=pal["muted"])),
                      yaxis=dict(range=[1, 0], title=dict(text="Top to bottom of the window", font=dict(color=pal["muted"], size=12)),
                                 tickformat=".0%", gridcolor=pal["grid"], zeroline=False, tickfont=dict(color=pal["muted"])))
    return fig


def density(x, y, title: str, what: str, pal: dict, points: bool = False) -> go.Figure:
    """A map of the window: how many of `what` fell in each part of it."""
    fig = go.Figure(go.Histogram2d(x=x, y=y, xbins=dict(start=0, end=1, size=1 / 40), ybins=dict(start=0, end=1, size=1 / 24),
                                   colorscale=pal["scale"], zmin=0, colorbar=dict(title=dict(text=what, font=dict(color=pal["muted"])),
                                                                                  tickfont=dict(color=pal["muted"]), thickness=12),
                                   hovertemplate="%{x:.0%} across, %{y:.0%} down<br>%{z} " + what.lower() + "<extra></extra>"))
    if points:
        fig.add_trace(go.Scatter(x=x, y=y, mode="markers", marker=dict(size=7, color=pal["mark"], line=dict(width=1.5, color="rgba(0,0,0,0.55)")),
                                 hoverinfo="skip"))
    return _window(fig, title, pal)


def trail(moves: pd.DataFrame, clicks: pd.DataFrame, title: str, pal: dict) -> go.Figure:
    """One tester's mouse path on one page, in the order it happened, with their clicks marked."""
    fig = go.Figure(go.Scatter(x=moves["x"], y=moves["y"], mode="lines+markers", line=dict(width=2, color=pal["line"]),
                               marker=dict(size=4, color=pal["line"]), text=moves["ts"].dt.strftime("%H:%M:%S"),
                               hovertemplate="%{text}<br>%{x:.0%} across, %{y:.0%} down<extra></extra>"))
    if not clicks.empty:
        fig.add_trace(go.Scatter(x=clicks["x"], y=clicks["y"], mode="markers", text=clicks["label"].fillna(""),
                                 marker=dict(size=13, symbol="x", color=pal["mark"], line=dict(width=1, color="rgba(0,0,0,0.6)")),
                                 hovertemplate="Clicked: %{text}<extra></extra>"))
    return _window(fig, title, pal)


def by_tester(clicks: pd.DataFrame, moves: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for who in sorted(set(clicks["user_email"]) | set(moves["user_email"])):
        c, m = clicks[clicks["user_email"] == who], moves[moves["user_email"] == who]
        ts = pd.concat([c["ts"], m["ts"]])
        rows.append({"Tester": who, "Clicks": len(c), "Mouse samples": len(m), "Minutes moving": round(len(m) * SAMPLE_SECONDS / 60, 1),
                     "Pages": len(set(c["page"]) | set(m["page"])), "First seen": ts.min(), "Last seen": ts.max()})
    return pd.DataFrame(rows).sort_values("Last seen", ascending=False).reset_index(drop=True) if rows else pd.DataFrame()


def render() -> None:
    st.title("Tracker")
    st.caption("Where signed-in testers click and where the mouse goes on the dashboard. Admin only. "
               "Positions are shares of the browser window. Nothing typed is ever recorded.")
    c1, c2, c3 = st.columns([1, 1.5, 1.5])
    days = c1.selectbox("Period", list(PERIODS), index=1, format_func=PERIODS.get)
    if not tracker.enabled():
        st.warning("Tracking is switched off (TRACKER_ENABLED is false), so nothing new is being recorded.")
    df = load_tracking_df(days)
    if df.empty:
        st.info("Nothing recorded in this period yet. A tester's clicks arrive within a second or two; the mouse trail follows about every 15 seconds.")
        return
    clicks, moves = tracker.frames(df)
    testers = sorted(set(clicks["user_email"]) | set(moves["user_email"]))
    pages = sorted(set(clicks["page"]) | set(moves["page"]))
    who = c2.selectbox("Tester", ["Everyone"] + testers)
    page = c3.selectbox("Page", ["Every page"] + pages)
    if who != "Everyone":
        clicks, moves = clicks[clicks["user_email"] == who], moves[moves["user_email"] == who]
    if page != "Every page":
        clicks, moves = clicks[clicks["page"] == page], moves[moves["page"] == page]
    pal = _palette()
    where = page if page != "Every page" else "every page"
    whose = who if who != "Everyone" else "all testers"
    last = pd.concat([clicks["ts"], moves["ts"]]).max()
    k = st.columns(5)
    k[0].metric("Testers", len(set(clicks["user_email"]) | set(moves["user_email"])))
    k[1].metric("Pages", len(set(clicks["page"]) | set(moves["page"])))
    k[2].metric("Clicks", f"{len(clicks):,}")
    k[3].metric("Mouse samples", f"{len(moves):,}")
    k[4].metric("Last seen (UTC)", last.strftime("%d %b %H:%M") if pd.notna(last) else "n/a")

    t_click, t_mouse, t_who, t_trail, t_data = st.tabs(["Clicks", "Mouse", "Testers", "A tester's trail", "Data"])
    with t_click:
        if clicks.empty:
            st.info("No clicks for this choice.")
        else:
            st.plotly_chart(density(clicks["x"], clicks["y"], f"Where clicks land: {where}, {whose}", "Clicks", pal, points=len(clicks) <= 400),
                            use_container_width=True)
            st.subheader("What gets clicked most")
            st.dataframe(tracker.most_clicked(clicks), use_container_width=True, hide_index=True)
    with t_mouse:
        if moves.empty:
            st.info("No mouse movement for this choice.")
        else:
            st.plotly_chart(density(moves["x"], moves["y"], f"Where the mouse spends its time: {where}, {whose}", "Samples", pal), use_container_width=True)
            per = (moves.groupby("page").size().mul(SAMPLE_SECONDS / 60).round(1).sort_values(ascending=False)
                        .rename("Minutes with the mouse moving").reset_index().rename(columns={"page": "Page"}))
            st.subheader("Time with the mouse moving, by page")
            st.dataframe(per, use_container_width=True, hide_index=True)
    with t_who:
        st.dataframe(by_tester(clicks, moves), use_container_width=True, hide_index=True)
    with t_trail:
        if moves.empty:
            st.info("No mouse movement for this choice.")
        else:
            a, b = st.columns(2)
            tw = a.selectbox("Tester", sorted(set(moves["user_email"])), key="trail_who")
            mine = moves[moves["user_email"] == tw]
            tp = b.selectbox("Page", sorted(set(mine["page"])), key="trail_page")
            mine = mine[mine["page"] == tp]
            starts = mine.groupby("trail")["ts"].min().sort_values(ascending=False).head(40)
            pick = st.selectbox("Stretch (each is up to about 30 seconds of movement)", list(starts.index),
                                format_func=lambda i: starts[i].strftime("%d %b, %H:%M:%S UTC"))
            seg = mine[mine["trail"] == pick].sort_values("ts")
            lo, hi = seg["ts"].min(), seg["ts"].max() + pd.Timedelta(seconds=2)
            near = clicks[(clicks["user_email"] == tw) & (clicks["page"] == tp) & (clicks["ts"] >= lo - pd.Timedelta(seconds=2)) & (clicks["ts"] <= hi)]
            st.plotly_chart(trail(seg, near, f"{tw} on {tp}: the mouse path from {lo:%H:%M:%S}", pal), use_container_width=True)
            st.caption("The line runs in the order the mouse moved. A cross is a click made during the stretch.")
    with t_data:
        show = clicks[["ts", "user_email", "page", "label", "tag", "tid", "href", "x", "y", "sy", "w", "h"]].rename(columns={
            "ts": "When (UTC)", "user_email": "Tester", "page": "Page", "label": "Clicked", "tag": "Kind", "tid": "Element",
            "href": "Link", "x": "Across", "y": "Down", "sy": "Scrolled", "w": "Window width", "h": "Window height"})
        st.dataframe(show, use_container_width=True, hide_index=True)
        st.download_button("Download the clicks as CSV", show.to_csv(index=False).encode(), "tracker_clicks.csv", "text/csv")
