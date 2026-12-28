"""The Backtester's arithmetic, on cases worked out by hand."""
import numpy as np
import pandas as pd

from fixed_income import backtest as BT


def _curve(days=11, **moves):
    idx = pd.date_range("2026-03-02", periods=days)      # a Monday
    base = {"6M": 4.0, "1Y": 4.0, "2Y": 4.1, "3Y": 4.2, "5Y": 4.4, "7Y": 4.6, "10Y": 4.9, "20Y": 5.4, "30Y": 5.5}
    df = pd.DataFrame({k: v for k, v in base.items()}, index=idx, dtype=float)
    for t, bp in moves.items():
        df[t] += np.linspace(0, bp / 100, days)
    return df


def test_a_dv01_matched_curve_counts_each_leg_once():
    parallel = BT.trade_level(_curve(**{"2Y": 50, "10Y": 50}), "Curve", ["2Y", "10Y"])
    assert abs(parallel.iloc[-1] - parallel.iloc[0]) < 1e-9
    steeper = BT.trade_level(_curve(**{"2Y": -10}), "Curve", ["2Y", "10Y"])
    assert abs((steeper.iloc[-1] - steeper.iloc[0]) * 100 - 10) < 1e-9
    fly = BT.trade_level(_curve(**{"2Y": 20, "5Y": 20, "10Y": 20}), "Fly", ["2Y", "5Y", "10Y"])
    assert abs(fly.iloc[-1] - fly.iloc[0]) < 1e-9


def test_an_outright_receiver_earns_carry_on_an_upward_curve_and_a_payer_pays_it():
    df = _curve()
    # one year forward, ten-year: about roll 5bp + (11Y less 1Y) / 10 = 9.5bp
    rate = BT.carry_rate(df.iloc[0], "Outright", ["10Y"])
    assert 13 < rate < 16
    rec, _ = BT.carry_path(df, df.index, "Outright", ["10Y"], True)
    pay, _ = BT.carry_path(df, df.index, "Outright", ["10Y"], False)
    assert abs(rec.sum() - rate * 10 / 365.25) < 1e-6 and abs(rec.sum() + pay.sum()) < 1e-9


def test_weekends_are_not_trading_days_but_still_earn_carry():
    df = BT.weekdays(_curve())
    assert len(df) == 9 and df.index.dayofweek.max() == 4
    day, rate = BT.carry_path(df, df.index, "Outright", ["10Y"], True)
    monday = day[day.index.dayofweek == 0].iloc[-1]
    assert abs(monday - 3 * rate.iloc[0] / 365.25) < 1e-6
    assert abs(BT.years(pd.DatetimeIndex(["2025-01-01", "2026-01-01"])) - 1) < 0.001
