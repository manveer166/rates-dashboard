"""The maths behind the desk pages: structures, meeting pricing, bond yields, conversion factors, swap closes."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from data import freshness
from data.fetchers import sdr
from fixed_income import basis as X
from fixed_income import bonds as B
from fixed_income import meetings as M
from fixed_income import structures as S


# ── structures ───────────────────────────────────────────────────────────
def _frame():
    idx = pd.bdate_range("2025-01-01", periods=300)
    base = np.linspace(4.0, 4.5, 300)
    return pd.DataFrame({"2Y": base, "5Y": base + 0.10, "10Y": base + 0.30, "30Y": base + 0.60, "SOFR_10Y": base - 0.10,
                         "UK_10Y": base + 0.50, "DE_10Y": base - 1.50}, index=idx)


def test_parse_reads_the_desk_shorthand():
    assert S.parse("2s10s").legs == [("UST", "2Y", -1.0), ("UST", "10Y", 1.0)]
    assert S.parse("uk 2s5s10s").kind == "fly" and S.parse("uk 2s5s10s").legs[1] == ("GILT", "5Y", 2.0)
    assert S.parse("sofr 5y").unit == "%" and S.parse("sofr 5y").columns == ["SOFR_5Y"]
    assert S.parse("10y swap spread").columns == ["SOFR_10Y", "10Y"]
    assert S.parse("us 10y vs de 10y").columns == ["10Y", "DE_10Y"]
    assert S.parse("uk swap 2s10s").legs[0][0] == "SONIA"
    assert S.parse("banana") is None and S.parse("") is None


def test_levels_and_units():
    df = _frame()
    assert S.series(df, S.parse("2s10s")).iloc[-1] == pytest.approx(30.0)
    assert S.series(df, S.parse("2s5s10s")).iloc[-1] == pytest.approx(-10.0)      # 2*5Y - 2Y - 10Y
    assert S.series(df, S.parse("10y swap spread")).iloc[-1] == pytest.approx(-40.0)
    assert S.series(df, S.parse("10y")).iloc[-1] == pytest.approx(4.8)
    assert S.series(df, S.parse("jp 10y")).empty


def test_stats_changes_are_bp_for_outrights_too():
    st = S.stats(S.series(_frame(), S.parse("10y")), "%")
    assert st["d1"] == pytest.approx(0.5 / 299 * 100, rel=1e-6)
    assert 99 <= st["pct1y"] <= 100


def test_roll_is_down_the_curve():
    df = _frame()
    assert S.roll_3m(df, S.parse("10y")) < 0            # an upward-sloping curve rolls to a lower yield
    assert np.isnan(S.roll_3m(df, S.parse("2y")))       # nothing quoted below 2y in this frame


# ── meeting pricing ──────────────────────────────────────────────────────
def test_fed_funds_month_without_a_meeting_gives_the_rate_outright():
    strip = pd.DataFrame({"month": pd.to_datetime(["2027-01-01", "2027-02-01", "2027-03-01"]), "rate": [4.165, 4.39, 4.40]})
    p = M.from_fed_funds(strip, date(2026, 12, 17), 4.14)
    jan = p.iloc[0]
    assert jan["Meeting"] == pd.Timestamp("2027-01-27") and jan["Rate after"] == pytest.approx(4.39)
    assert jan["Move (bp)"] == pytest.approx(25.0) and jan["Share of 25bp"] == 100


def test_traded_path_matches_each_swap_to_its_meeting():
    meet = pd.DataFrame({"day": pd.to_datetime(["2026-12-15"] * 3), "index": ["SONIA", "SONIA", "ESTR"],
                         "start": pd.to_datetime(["2027-02-04", "2027-03-18", "2026-12-23"]),
                         "end": pd.to_datetime(["2027-03-18", "2027-04-29", "2027-02-10"]), "rate": [4.318, 4.4135, 2.699],
                         "trades": [29, 13, 8], "notional": [1e9] * 3})
    boe = M.from_traded("BoE", meet, date(2026, 12, 15), 3.986)
    assert list(boe["Meeting"].dt.strftime("%Y-%m-%d")) == ["2027-02-04", "2027-03-18"]
    assert boe.iloc[1]["Move (bp)"] == pytest.approx(9.6, abs=0.1)
    ecb = M.from_traded("ECB", meet, date(2026, 12, 15), 2.443)
    assert ecb.iloc[0]["Meeting"] == pd.Timestamp("2026-12-17") and ecb.iloc[0]["Share of 25bp"] == 102


def test_fitted_path_recovers_a_step():
    # a curve built from SONIA at 4.00% until the 4 February meeting, then 4.25% flat
    asof, m1 = date(2026, 12, 15), date(2027, 2, 4)
    months = np.arange(1, 25)
    on = lambda d: np.log1p(0.04 / 365) * 365 if d < (m1 - asof).days else np.log1p(0.0425 / 365) * 365  # noqa: E731
    zero = [np.mean([on(d) for d in range(int(m * 365 / 12))]) * 100 for m in months]
    old = M.MEETINGS["BoE"]
    M.MEETINGS["BoE"] = ["2027-02-04", "2027-03-18", "2027-04-29"]
    try:
        p = M.from_fitted("BoE", pd.Series(zero, index=months), asof, 4.0)
    finally:
        M.MEETINGS["BoE"] = old
    assert p.iloc[0]["Rate after"] == pytest.approx(4.25, abs=0.01)
    assert abs(p.iloc[1]["Move (bp)"]) < 1.0


# ── bonds and the basis ──────────────────────────────────────────────────
def test_par_bond_yields_its_coupon_on_a_coupon_date():
    assert B.ytm(100.0, 4.5, "2026-11-15", "2036-11-15") == pytest.approx(4.5, abs=1e-6)
    assert B.cashflows(4.5, "2026-11-15", "2036-11-15")[2] == pytest.approx(0.0)


def test_accrued_runs_actual_over_actual():
    _, _, acc, _ = B.cashflows(4.0, "2026-08-15", "2036-11-15")       # 92 of 184 days into the period
    assert acc == pytest.approx(1.0, abs=0.01)


def test_conversion_factor_is_one_at_six_percent():
    assert X.conversion_factor(6.0, "2036-03-15", "2027-03-01", "quarter") == pytest.approx(1.0, abs=1e-4)
    # 6y8m to run rounds down to 6y6m: the factor is the price at 6% of a 4.5% bond with 13 coupons left
    assert X.conversion_factor(4.5, "2033-11-15", "2027-03-01", "quarter") == pytest.approx(
        B.dirty_from_yield(6.0, 4.5, "2027-05-15", "2033-11-15") / 100.0, abs=1e-4)
    assert X.conversion_factor(3.0, "2052-11-15", "2027-03-01", "quarter") < X.conversion_factor(5.0, "2052-11-15", "2027-03-01", "quarter")


def test_front_month_skips_the_delivery_month():
    assert X.front_month(date(2026, 12, 17)) == (2027, 3)
    assert X.front_month(date(2027, 2, 28)) == (2027, 3)
    assert X.front_month(date(2027, 3, 1)) == (2027, 6)


def test_rich_cheap_finds_the_bond_that_was_moved():
    day = date(2026, 12, 15)
    settle = B.next_business_day(day)
    mats = pd.date_range("2027-08-15", "2056-08-15", periods=70).normalize()
    rows = []
    for i, m in enumerate(mats):
        yrs = (m - settle).days / 365.25
        y = 4.2 + 0.9 * (1 - np.exp(-yrs / 8))
        cpn = round(y * 8) / 8
        price = B.dirty_from_yield(y, cpn, settle, m) - B.cashflows(cpn, settle, m)[2]
        rows.append({"cusip": f"C{i:03d}", "coupon": cpn, "maturity": m, "price": price, "otr": False})
    bonds = pd.DataFrame(rows)
    k = 30
    y_k = B.ytm(bonds.loc[k, "price"], bonds.loc[k, "coupon"], settle, bonds.loc[k, "maturity"])
    bonds.loc[k, "price"] = B.dirty_from_yield(y_k + 0.10, bonds.loc[k, "coupon"], settle, bonds.loc[k, "maturity"]) - B.cashflows(bonds.loc[k, "coupon"], settle, bonds.loc[k, "maturity"])[2]
    rc, info = B.rich_cheap(bonds, day)
    assert info["rms_bp"] < 2.0
    assert rc.sort_values("spread_bp").iloc[-1]["cusip"] == "C030"
    assert rc.set_index("cusip").loc["C030", "spread_bp"] == pytest.approx(10.0, abs=2.0)


# ── swap closes and freshness ────────────────────────────────────────────
def _trade(index, hour, start, end, rate, package=False):
    return {"index": index, "exec": pd.Timestamp(f"2026-12-15 {hour:02d}:00"), "start": pd.Timestamp(start), "end": pd.Timestamp(end),
            "rate": rate, "notional": 1e8, "package": package}


def test_swap_close_needs_three_trades_and_ignores_off_market_and_packages():
    t = pd.DataFrame([_trade("SOFR", 20, "2026-12-17", "2036-12-17", 4.45), _trade("SOFR", 20, "2026-12-17", "2036-12-17", 4.46),
                      _trade("SOFR", 21, "2026-12-17", "2036-12-17", 4.47), _trade("SOFR", 21, "2026-12-17", "2036-12-17", 3.00),
                      _trade("SOFR", 21, "2026-12-17", "2036-12-17", 9.99, package=True),
                      _trade("SOFR", 20, "2026-12-17", "2031-12-17", 4.38), _trade("SOFR", 20, "2026-12-17", "2031-12-17", 4.39)])
    levels, counts = sdr.curve(t)
    assert levels == {"SOFR_10Y": 4.46}
    assert counts["SOFR_10Y"] == 3 and counts["SOFR_5Y"] == 2


def test_despike_drops_a_lone_bad_day_and_keeps_a_real_shift():
    idx = pd.bdate_range("2026-11-02", periods=12)
    cur = pd.DataFrame({"A": [4.5] * 5 + [3.7] + [4.5] * 6, "B": [4.5] * 6 + [4.8] * 6}, index=idx)
    out = sdr.despike(cur)
    assert np.isnan(out["A"].iloc[5]) and out["A"].notna().sum() == 11
    assert out["B"].notna().all()


def test_freshness_names_a_stopped_feed(tmp_path, monkeypatch):
    monkeypatch.setattr(freshness, "FILE", tmp_path / "freshness.json")
    idx = pd.bdate_range("2026-11-02", "2026-12-16")
    m = pd.DataFrame({"10Y": 4.8, "MOVE": np.nan}, index=idx)
    m.loc[:"2026-11-10", "MOVE"] = 90.0
    freshness.record(m, {"FRED": "series does not exist"})
    rep = freshness.report(today="2026-12-17").set_index("Feed")
    assert rep.loc["US Treasury curve", "Status"] == "on time"
    assert rep.loc["MOVE (rates implied vol)", "Status"] == "stopped"
    assert rep.loc["SOFR swap curve", "Status"] == "missing"
    lines = freshness.problems()
    assert any("MOVE" in x for x in lines) and any("FRED did not load" in x for x in lines)


def test_freshness_names_a_late_feed_before_it_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(freshness, "FILE", tmp_path / "freshness.json")
    m = pd.DataFrame({"GB_10Y": [5.1], "10Y": [5.0]}, index=[pd.Timestamp("2026-12-17")])
    freshness.record(m)
    assert not any("Gilt" in x for x in freshness.running_late(today="2026-12-22"))      # 3 days: normal
    late = freshness.running_late(today="2026-12-27")
    assert any("Gilt curve: last print 2026-12-17" in x and "Bank of England" in x for x in late)
    assert not any("Gilt" in x for x in freshness.running_late(today="2026-12-30"))      # by then it has stopped


def test_freshness_reads_the_real_last_print_from_a_filled_master(tmp_path, monkeypatch):
    monkeypatch.setattr(freshness, "FILE", tmp_path / "freshness.json")                  # the live site has no record
    idx = pd.date_range("2026-12-01", "2026-12-24")
    m = pd.DataFrame({"GB_10Y": np.arange(24.0), "10Y": np.arange(24.0)}, index=idx)
    m.loc["2026-12-18":, "GB_10Y"] = np.nan
    m = m.ffill(limit=freshness.FILLED)
    rep = freshness.report(m, today="2026-12-28").set_index("Feed")
    assert rep.loc["Gilt curve", "Last print"] == "2026-12-17"
    assert rep.loc["US Treasury curve", "Last print"] == "2026-12-24"


def test_trade_builder_sizes_legs_on_the_real_dv01():
    import ast
    from pathlib import Path
    src = (Path(__file__).parents[1] / "dashboard" / "views" / "25_Trade_Builder.py").read_text()
    keep = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "dv01_per_100"
            or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TENOR_YEARS"]
    ns = {}
    exec(compile(ast.Module(keep, []), "builder", "exec"), ns)
    ten, two = ns["dv01_per_100"]("10Y", 5.04), ns["dv01_per_100"]("2Y", 4.85)
    assert abs(ten - 0.0778) < 0.0005 and abs(two - 0.0188) < 0.0003     # $ a bp per $100 of par
    assert 410 < 100 * ten / two < 418                                    # $mm of 2Y against $100mm of 10Y


def test_an_agent_without_a_page_gets_no_link():
    from dashboard.components import agents_hub
    assert agents_hub._link("chartist", "Open") == "" and "Agent_Singh" in agents_hub._link("singh", "Open")
