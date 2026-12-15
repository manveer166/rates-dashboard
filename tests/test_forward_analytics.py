"""Forward-curve analytics: efficient frontier, realised-vol tools, breakevens vs oil."""

import math

import numpy as np
import pandas as pd

from fixed_income import frontier as F
from fixed_income import inflation_fv as I
from fixed_income import vol_tools as V

TEN = ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"]


def _curve(n=700, seed=1, base=None):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=n)
    base = np.array(base or [4.3, 4.25, 4.1, 3.9, 3.85, 3.9, 4.0, 4.2, 4.6, 4.7])
    x = np.linspace(-1, 1, len(TEN))
    f = rng.normal(0, 0.04, (n, 3)).cumsum(0)
    lv = base[None, :] + f[:, [0]] + 0.4 * f[:, [1]] * x + 0.2 * f[:, [2]] * (1 - x ** 2)
    lv += rng.normal(0, 0.004, lv.shape).cumsum(0)
    return pd.DataFrame(lv, index=idx, columns=TEN)


def test_flat_curve_forwards_equal_par_and_carry_nothing():
    idx = pd.bdate_range("2026-01-01", periods=3)
    book = F.forward_book(pd.DataFrame(np.full((3, len(TEN)), 4.0), index=idx, columns=TEN), "X")
    assert np.allclose(book.levels.to_numpy(), 4.0, atol=1e-6)
    assert np.allclose(book.carry.to_numpy(), 0.0, atol=1e-6)


def test_par_yields_come_back_and_grid_is_between_quoted_points():
    cv = _curve(5)
    tt = np.array([F.TENOR_YEARS[c] for c in TEN])
    D = F.discount_grid(tt, cv.to_numpy() / 100)
    for ten in ("2Y", "10Y", "30Y"):
        t = int(F.TENOR_YEARS[ten])
        assert np.allclose(F.forward_rates(D, 0, t) * 100, cv[ten].to_numpy(), atol=1e-6)
    book = F.forward_book(cv, "US")
    assert "10y10y" in book.levels.columns and "4y1y" not in book.levels.columns
    assert all(F._parse(n)[0] >= 1 for n in book.levels.columns)


def test_receiver_carry_positive_on_rising_forwards():
    idx = pd.bdate_range("2026-01-01", periods=3)
    up = pd.DataFrame([np.linspace(3.0, 5.0, len(TEN))] * 3, index=idx, columns=TEN)
    book = F.forward_book(up, "X")
    assert (book.carry.iloc[-1] > -1e-9).mean() > 0.8  # an upward-sloping forward curve pays the receiver


def test_structures_and_iso_vol_weights():
    names = ["1y1y", "1y2y", "1y4y", "2y1y", "2y3y", "3y2y", "5y5y", "10y10y"]
    sts = F.structures(names)
    by = {s["name"]: s for s in sts}
    assert by["1y1y-1y2y"]["legs"] == {"1y1y": -1.0, "1y2y": 1.0}        # same start
    assert "5y5y-10y10y" in by                                          # back to back
    assert by["1y1y-1y2y-1y4y"]["legs"]["1y2y"] == 2.0                 # same-start fly
    assert "1y1y-2y1y-3y2y" in by                                       # chain fly
    iso = F.iso_vol(by["1y1y-1y2y"], pd.Series({"1y1y": 100.0, "1y2y": 50.0}))
    assert iso["legs"] == {"1y1y": -1.0, "1y2y": 2.0} and iso["name"].endswith("*")
    assert F.iso_vol(by["1y1y-1y2y"], pd.Series({"1y1y": 50.0, "1y2y": 50.0})) is None


def test_efficient_frontier_flags_the_upper_edge():
    t = pd.DataFrame({"Vol60": [10, 20, 30, 15, 25], "ERet": [5, 4, 9, 6, 8]})
    assert F.efficient_frontier(t).tolist() == [True, False, True, True, True]


def test_scan_runs_and_is_consistent():
    book = F.forward_book(_curve(), "US")
    t = F.scan(book)
    assert set(t["Type"]) >= {"Outright", "Curve", "Fly"}
    assert (t["Vol60"] >= F.MIN_VOL).all()
    r = t.iloc[0]
    assert math.isclose(r["ERet_Rcv"], r["Carry"] + r["Convexity"], abs_tol=1e-9)
    assert math.isclose(r["Sharpe60"], abs(r["ERet_Rcv"]) / r["Vol60"], rel_tol=1e-9)
    assert (t[t["Type"] == "Outright"]["Convexity"] > 0).all()  # receivers are long gamma
    s = F.summary(t, F.opportunity_set(book))
    assert s["environment"] in ("carry", "convexity") and len(s["best"]) == 5
    import json
    json.dumps(s)  # plain types only


def test_hedged_pricer_removes_a_shared_factor():
    book = F.forward_book(_curve(seed=3), "US")
    hp = V.hedged_pricer(book, {"2y1y": -1, "10y10y": 1}, {"10y10y": 1}, window=120, side="Pay")
    assert len(hp) > 300 and hp["Beta"].notna().all()
    st = V.pnl_stats(hp["PnL"])
    assert set(st) >= {"sharpe", "vol_ann", "max_drawdown"}


def test_conditional_curve_effective_strike():
    book = F.forward_book(_curve(seed=5), "US")
    r = V.conditional_curve(book, "3y2y", "10y20y", 1.0, payers=True, n_paths=4000)
    assert math.isclose(r["effective_curve_strike"], r["strike_long"] - r["strike_short"] + r["net_premium"], abs_tol=1e-9)
    assert r["grid_exact"].loc["+0", "-150"] == -r["net_premium"]   # a big rally: both payers expire
    rr = V.conditional_curve(book, "3y2y", "10y20y", 1.0, payers=False, n_paths=4000)
    assert math.isclose(rr["effective_curve_strike"], rr["strike_long"] - rr["strike_short"] - rr["net_premium"], abs_tol=1e-9)


def test_option_expected_return():
    r = V.option_expected_return(80, 100, 0.5)
    assert math.isclose(r["exp_return"], -0.2) and math.isclose(r["exp_return_ann"], -0.4)


def test_breakeven_fair_value_recovers_oil_beta():
    rng = np.random.default_rng(2)
    idx = pd.bdate_range("2023-01-02", periods=600)
    brent = 80 * np.exp(np.cumsum(rng.normal(0, 0.02, len(idx))))
    be = (2.0 + 0.5 * np.log(brent / 80)) + rng.normal(0, 0.01, len(idx))  # 50bp per unit of ln(Brent)
    h = pd.DataFrame({"US_BE_10Y": be, "BRENT": brent}, index=idx)
    r = I.fair_value(h, "US_BE_10Y", 504, use_usd=False)
    assert r["signal"] and r["r2"] > 0.9
    assert math.isclose(r["oil_beta_bp_per_10pct"], 50 * math.log(1.1), rel_tol=0.05)
    h["US_BE_10Y"] = 2.0 + rng.normal(0, 0.1, len(idx))  # unrelated to oil
    assert I.fair_value(h, "US_BE_10Y", 504, use_usd=False)["signal"] is False
