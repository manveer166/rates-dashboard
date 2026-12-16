"""The Book page's table: P&L in green and red, a small P&L-since-open chart in each row that opens into a larger
one when clicked, and every figure with or without trading costs.

Pure functions of the rows agent/ledger.view() returns, so they can be tested without the desk. Each row carries
`pnl` (bp after costs), `tcost` (the round-trip cost in bp, taken once at the open) and `path`
([[day, pnl after costs], ...] from the open to the latest mark). With costs off, every P&L figure and point has
`tcost` added back, and E[return] does too, since it is quoted less the same round-trip cost.

The expanding row is CSS only: a hidden checkbox in the chart cell, and `tr:has(input:checked) + tr` shows the row
under it. Streamlit renders it with st.markdown(unsafe_allow_html=True).
"""

from __future__ import annotations

import html
import re
from datetime import date

UP, DOWN, FLAT = "#4ade80", "#f87171", "#94a8c9"   # --c-success, --c-danger, --c-text-2

CSS = """
<style>
.mm-book-wrap { overflow-x: auto; margin: 4px 0 18px; }
table.mm-book { width: 100%; border-collapse: collapse; font-size: 13.5px; }
table.mm-book th { text-align: left; font-weight: 600; color: var(--c-text-2, #94a8c9); font-size: 12px;
    padding: 8px 10px; border-bottom: 1px solid var(--c-bg-3, #233e6e); white-space: nowrap; }
table.mm-book td { padding: 7px 10px; border-bottom: 1px solid var(--c-bg-2, #1a3056); vertical-align: middle; }
table.mm-book .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
table.mm-book td.day { white-space: nowrap; }
table.mm-book tr.mm-tr.up td:first-child { box-shadow: inset 3px 0 0 #4ade80; }
table.mm-book tr.mm-tr.down td:first-child { box-shadow: inset 3px 0 0 #f87171; }
table.mm-book td.pnl { font-weight: 700; }
table.mm-book td.pnl.up { color: #4ade80; background: rgba(74, 222, 128, 0.08); }
table.mm-book td.pnl.down { color: #f87171; background: rgba(248, 113, 113, 0.08); }
table.mm-book td.spark { padding: 4px 8px; }
table.mm-book td.spark label { cursor: pointer; display: inline-block; border-radius: 5px; padding: 2px; line-height: 0; }
table.mm-book td.spark label:hover { background: var(--c-bg-2, #1a3056); }
table.mm-book td.spark input { display: none; }
table.mm-book tr.mm-tr:has(input:checked) td.spark label { box-shadow: 0 0 0 1px var(--c-accent, #4fc3f7); }
table.mm-book tr.mm-exp { display: none; }
table.mm-book tr.mm-tr:has(input:checked) + tr.mm-exp { display: table-row; }
table.mm-book tr.mm-exp td { background: var(--c-bg-1, #122340); padding: 12px 14px 10px; }
table.mm-book .mm-exp-in { max-width: 820px; }
table.mm-book .mm-exp-stats { color: var(--c-text-2, #94a8c9); font-size: 12.5px; margin-top: 4px; }
table.mm-book .mm-exp-stats b { color: var(--c-text-1, #e8eef9); }
table.mm-book td.why { color: var(--c-text-2, #94a8c9); min-width: 180px; }
table.mm-book td.why a { color: var(--c-accent, #4fc3f7); text-decoration: none; }
</style>
"""


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""), quote=True)


def bp(x, plus: bool = True) -> str:
    if x is None:
        return ""
    s = f"{x:+.1f}" if plus else f"{x:.1f}"
    return s.replace("-", "−")


def tone(x) -> str:
    if x is None or abs(x) < 0.05:
        return "flat"
    return "up" if x > 0 else "down"


def shown(x: float | None, cost: float, costs: bool) -> float | None:
    """A P&L or E[return] figure as shown: as stored (after costs), or with the round-trip cost added back."""
    if x is None:
        return None
    return round(x if costs else x + (cost or 0.0), 1)


def series(row: dict, costs: bool) -> list[tuple[str, float]]:
    """The row's P&L path as shown. A row without a path is a single point at its current P&L."""
    c = row.get("tcost") or 0.0
    pts = [(str(d), float(v)) for d, v in (row.get("path") or []) if v is not None]
    if not pts and row.get("pnl") is not None:
        pts = [(str(row.get("marked") or row.get("opened") or ""), float(row["pnl"]))]
    return [(d, v if costs else round(v + c, 1)) for d, v in pts]


def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
        return f"{d.day} {d:%b}"
    except ValueError:
        return iso


def _scale(vals: list[float], lo: float, hi: float):
    vmin, vmax = min(vals + [0.0]), max(vals + [0.0])
    if vmax - vmin < 1e-9:
        vmin, vmax = vmin - 1, vmax + 1
    pad = (vmax - vmin) * 0.08
    vmin, vmax = vmin - pad, vmax + pad
    return lambda v: hi - (v - vmin) / (vmax - vmin) * (hi - lo), vmin, vmax


def sparkline(pts: list[tuple[str, float]], w: int = 112, h: int = 28) -> str:
    """A small P&L-since-open line with the zero line, in green or red by where it ends."""
    if not pts:
        return ""
    vals = [v for _, v in pts]
    y, _, _ = _scale(vals, 3, h - 3)
    n = len(pts)
    xs = [3 + (w - 6) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
    col = {"up": UP, "down": DOWN}.get(tone(vals[-1]), FLAT)
    line = " ".join(f"{x:.1f},{y(v):.1f}" for x, v in zip(xs, vals))
    z = y(0.0)
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="P&amp;L since open">'
            f'<line x1="2" x2="{w - 2}" y1="{z:.1f}" y2="{z:.1f}" stroke="{FLAT}" stroke-opacity=".45" '
            f'stroke-dasharray="2 2" stroke-width="1"/>'
            + (f'<polyline points="{line}" fill="none" stroke="{col}" stroke-width="1.6" '
               f'stroke-linejoin="round" stroke-linecap="round"/>' if n > 1 else "")
            + f'<circle cx="{xs[-1]:.1f}" cy="{y(vals[-1]):.1f}" r="2.3" fill="{col}"/></svg>')


def chart(pts: list[tuple[str, float]], other: list[tuple[str, float]], uid: str, costs: bool) -> str:
    """The larger chart under a row: P&L since open, green above zero and red below, every mark with its value on
    hover, and the other basis (before or after costs) as a faint dashed line."""
    if not pts:
        return ""
    W, H, L, R, T, B = 760, 190, 48, 64, 14, 26
    vals = [v for _, v in pts] + [v for _, v in other]
    y, vmin, vmax = _scale(vals, T, H - B)
    n = len(pts)
    xs = [L + (W - L - R) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
    z = y(0.0)
    uid = re.sub(r"[^A-Za-z0-9_-]", "_", uid)
    ln = " ".join(f"{x:.1f},{y(v):.1f}" for x, (_, v) in zip(xs, pts))
    area = f"{xs[0]:.1f},{z:.1f} {ln} {xs[-1]:.1f},{z:.1f}"
    g = [f'<defs><clipPath id="a{uid}"><rect x="0" y="0" width="{W}" height="{z:.1f}"/></clipPath>'
         f'<clipPath id="b{uid}"><rect x="0" y="{z:.1f}" width="{W}" height="{H}"/></clipPath></defs>']
    drawn: list[float] = []
    for v in sorted({0.0, round(vmin, 1), round(vmax, 1)}, key=lambda v: v != 0):  # zero first, then low and high
        if v != 0 and any(abs(y(v) - y0) < 13 for y0 in drawn):
            continue  # too close to a label already drawn
        drawn.append(y(v))
        dash = "" if v == 0 else ' stroke-dasharray="3 3"'
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{FLAT}" '
                 f'stroke-opacity="{0.55 if v == 0 else 0.15}" stroke-width="1"{dash}/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="{FLAT}">'
                 f'{bp(v) if v else "0"}</text>')
    if n > 1:
        g.append(f'<polygon points="{area}" fill="{UP}" fill-opacity=".2" clip-path="url(#a{uid})"/>'
                 f'<polygon points="{area}" fill="{DOWN}" fill-opacity=".2" clip-path="url(#b{uid})"/>')
    if len(other) == n and n > 1:
        ol = " ".join(f"{x:.1f},{y(v):.1f}" for x, (_, v) in zip(xs, other))
        g.append(f'<polyline points="{ol}" fill="none" stroke="{FLAT}" stroke-opacity=".55" stroke-width="1.2" '
                 f'stroke-dasharray="4 3"/>')
    if n > 1:
        g.append(f'<polyline points="{ln}" fill="none" stroke="{UP}" stroke-width="2" clip-path="url(#a{uid})"/>'
                 f'<polyline points="{ln}" fill="none" stroke="{DOWN}" stroke-width="2" clip-path="url(#b{uid})"/>')
    every = n <= 12
    for i, (x, (d, v)) in enumerate(zip(xs, pts)):
        col = {"up": UP, "down": DOWN}.get(tone(v), FLAT)
        g.append(f'<circle cx="{x:.1f}" cy="{y(v):.1f}" r="3.2" fill="{col}"><title>{esc(_day(d))}: '
                 f'{bp(v)}bp</title></circle>')
        if every or i in (0, n - 1):
            g.append(f'<text x="{x:.1f}" y="{H - 8}" text-anchor="middle" font-size="11" fill="{FLAT}">'
                     f'{esc(_day(d))}</text>')
    last = pts[-1][1]
    lcol = {"up": UP, "down": DOWN}.get(tone(last), FLAT)
    g.append(f'<text x="{xs[-1] + 8:.1f}" y="{y(last) + 4:.1f}" font-size="12" font-weight="700" '
             f'fill="{lcol}">{bp(last)}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:{W}px;display:block" role="img" '
            f'aria-label="P&amp;L since open">{"".join(g)}</svg>')


def _why(x: dict) -> str:
    w = x.get("why") or {}
    if w.get("url"):
        return f'<a href="{esc(w["url"])}" target="_blank" rel="noopener">{esc(w.get("title"))}</a>, {esc(w.get("date"))}'
    return esc(w.get("line", ""))


COLS = ["Opened", "Trade", "Entry", "Now", "Stop", "Target", "Exit", "Convexity", "E[return]", "Days", "P&L bp",
        "P&L since open", "Why it is on"]
NUM = {"Entry", "Now", "Stop", "Target", "Convexity", "E[return]", "Days", "P&L bp"}


def table(rows: list[dict], costs: bool, key: str) -> str:
    """The book as an HTML table, every figure on the chosen basis."""
    head = "".join(f'<th class="{"num" if c in NUM else ""}">{esc(c)}</th>' for c in COLS)
    body = []
    for i, x in enumerate(rows):
        c = x.get("tcost") or 0.0
        pnl, eret = shown(x.get("pnl"), c, costs), shown(x.get("eret"), c, costs)
        pts = series(x, costs)
        other = series(x, not costs)
        t = tone(pnl)
        uid = f"{key}-{i}-{x.get('id', '')}"
        hi = max(pts, key=lambda p: p[1]) if pts else None
        lo = min(pts, key=lambda p: p[1]) if pts else None
        stats = (f'Since {esc(_day(pts[0][0]))}: now <b>{bp(pnl)}bp</b>'
                 + (f' · best {bp(hi[1])} ({esc(_day(hi[0]))}) · worst {bp(lo[1])} ({esc(_day(lo[0]))})'
                    if len(pts) > 1 else "")
                 + f' · round-trip cost {bp(c, plus=False)}bp, ' + ("taken off" if costs else "added back")
                 + (f' · dashed: {"before" if costs else "after"} costs' if len(pts) > 1 else "")) if pts else ""
        body.append(
            f'<tr class="mm-tr {t}"><td class="day">{esc(_day(x.get("opened", "")))}</td><td>{esc(x.get("label"))}</td>'
            f'<td class="num">{esc(x.get("entry"))}</td><td class="num">{esc(x.get("now"))}</td>'
            f'<td class="num">{esc(x.get("stop"))}</td><td class="num">{esc(x.get("target"))}</td>'
            f'<td class="day">{esc(x.get("exit", ""))}</td><td class="num">{bp(x.get("conv"))}</td>'
            f'<td class="num">{bp(eret)}</td><td class="num">{esc(x.get("days"))}</td>'
            f'<td class="num pnl {t}">{bp(pnl)}</td>'
            f'<td class="spark"><label title="Click for the P&amp;L since it opened"><input type="checkbox">'
            f'{sparkline(pts)}</label></td><td class="why">{_why(x)}</td></tr>'
            f'<tr class="mm-exp"><td colspan="{len(COLS)}"><div class="mm-exp-in">'
            f'<div style="font-weight:600;margin-bottom:4px">{esc(x.get("label"))}: P&amp;L since it opened, bp, '
            f'{"after" if costs else "before"} costs</div>{chart(pts, other, uid, costs)}'
            f'<div class="mm-exp-stats">{stats}</div></div></td></tr>')
    return f'<div class="mm-book-wrap"><table class="mm-book"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def totals(rows: list[dict], costs: bool) -> tuple[float, float]:
    """(P&L as shown, the costs in it) summed over rows."""
    net = sum(x.get("pnl") or 0 for x in rows)
    cost = sum(x.get("tcost") or 0 for x in rows if x.get("pnl") is not None)
    return round(net if costs else net + cost, 1), round(cost, 1)
