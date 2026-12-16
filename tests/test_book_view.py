"""The Book table: colours, the P&L path, and the costs switch."""

from dashboard.components import book_view as bv

ROW = {"id": "20261210-1", "opened": "2026-12-10", "label": "EUR 2s3s steepener", "entry": "−1.6", "now": "−3.6",
       "stop": "−6.1", "target": "3.4", "exit": "7 Jan", "conv": -0.3, "eret": 11.9, "days": 5, "pnl": -3.8,
       "tcost": 2.0, "marked": "2026-12-15",
       "path": [["2026-12-10", -2.0], ["2026-12-11", -2.6], ["2026-12-14", -2.4], ["2026-12-15", -3.8]],
       "why": {"line": "At −1.6bp, the flattest in a year."}}


def test_costs_switch_moves_every_figure_by_the_cost():
    assert bv.shown(-3.8, 2.0, True) == -3.8
    assert bv.shown(-3.8, 2.0, False) == -1.8
    assert bv.shown(None, 2.0, False) is None
    assert [v for _, v in bv.series(ROW, False)] == [0.0, -0.6, -0.4, -1.8]
    assert bv.totals([ROW], True) == (-3.8, 2.0)
    assert bv.totals([ROW], False) == (-1.8, 2.0)


def test_colour_follows_the_figure_shown():
    assert bv.tone(-3.8) == "down" and bv.tone(4.1) == "up" and bv.tone(0.0) == "flat"
    flat = dict(ROW, pnl=-2.0, path=[["2026-12-15", -2.0]])
    on, off = bv.table([flat], True, "t"), bv.table([flat], False, "t")
    assert 'class="mm-tr down"' in on and 'class="num pnl down">−2.0<' in on
    assert 'class="mm-tr flat"' in off and ">+0.0<" in off


def test_row_has_a_sparkline_and_an_expanding_chart():
    h = bv.table([ROW], True, "open")
    assert h.count("<svg") == 2                       # the small one in the row and the large one under it
    assert 'type="checkbox"' in h and 'class="mm-exp"' in h
    assert "15 Dec: −3.8bp" in h                       # hover value on the last mark
    assert "round-trip cost 2.0bp, taken off" in h


def test_row_without_a_path_still_draws():
    h = bv.table([dict(ROW, path=None)], False, "x")
    assert "<svg" in h and "−1.8" in h
