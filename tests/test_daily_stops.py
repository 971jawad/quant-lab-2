import numpy as np
import pandas as pd
import pytest

from qlab.daily_stops import simulate_daily_stops


def fixture(n=18, side=1):
    idx = pd.date_range("2020-01-01", periods=n)
    d = pd.DataFrame({"open": 100., "high": 101., "low": 99., "close": 100.}, index=idx)
    signal = pd.Series(0., index=idx)
    signal.iloc[13:] = side
    return d, signal


@pytest.mark.parametrize("side,opening,high,low,closing", [(1, 90, 92, 88, 91), (-1, 110, 112, 108, 111)])
def test_gapped_stops_fill_at_adverse_open(side, opening, high, low, closing):
    d, signal = fixture(n=16, side=side)
    d.iloc[15] = [opening, high, low, closing]
    sim = simulate_daily_stops(d, signal, .1, trail_multiple=None)
    trade = sim.closed_trades.iloc[0]
    assert trade.exit_price == opening
    assert trade.exit_reason == "stop_gap"
    assert trade.net_R < -1
    assert len(sim.fills) == 2  # no same-day reentry after a gap barrier
    assert np.prod(1 + sim.returns) == pytest.approx(1 + trade.net_pnl)


def test_both_barriers_are_counted_and_stop_wins():
    d, signal = fixture(n=15)
    d.iloc[14] = [100, 113, 95, 102]
    sim = simulate_daily_stops(d, signal, 0, take_profit_multiple=3, trail_multiple=None)
    assert sim.ambiguous_count == 1
    assert sim.closed_trades.iloc[0].ambiguous_bar
    assert sim.closed_trades.iloc[0].exit_price == 96
    assert sim.closed_trades.iloc[0].net_R == pytest.approx(-1)
    assert len(sim.fills) == 2


def test_target_requires_strict_cross_and_is_three_R():
    d, signal = fixture(n=15)
    d.iloc[14] = [100, 112, 99, 110]
    sim = simulate_daily_stops(d, signal, 0, take_profit_multiple=3, trail_multiple=None)
    assert sim.closed_trades.empty
    assert sim.open_position["target"] == 112
    d.iloc[14] = [100, 112.01, 99, 110]
    hit = simulate_daily_stops(d, signal, 0, take_profit_multiple=3, trail_multiple=None)
    assert hit.closed_trades.iloc[0].net_R == pytest.approx(3)


def test_intrabar_high_cannot_ratchet_today_stop():
    d, signal = fixture(n=15)
    d.iloc[14] = [100, 120, 99, 100]
    sim = simulate_daily_stops(d, signal, 0)
    assert sim.closed_trades.empty
    assert sim.open_position["stop_next_bar"] == 96


def test_close_confirmed_trailing_applies_next_bar_only():
    d, signal = fixture(n=16)
    d.iloc[14] = [100, 116, 99, 115]
    d.iloc[15] = [116, 117, 104, 110]
    sim = simulate_daily_stops(d, signal, 0)
    expected_stop = 115 - 3 * ((13 * 2 + 17) / 14)
    trade = sim.closed_trades.iloc[0]
    assert trade.exit_date == str(d.index[15].date())
    assert trade.exit_price == pytest.approx(expected_stop)
    assert trade.exit_price > trade.entry_price


def test_closed_and_open_position_pnl_reconcile_daily_equity():
    d, signal = fixture(n=17)
    d.iloc[14] = [100, 106, 99, 105]
    d.iloc[15] = [110, 111, 109, 110]
    d.iloc[16] = [112, 116, 111, 115]
    signal.iloc[14] = 0  # close at bar 15; reenter at bar 16
    sim = simulate_daily_stops(d, signal, .1, trail_multiple=None)
    assert len(sim.closed_trades) == 1
    assert sim.open_position is not None
    assert sim.returns.iloc[14] > 0  # unrealized entry-day gain is already marked
    expected = 1 + sim.closed_trades.net_pnl.sum() + sim.open_position["unrealized_net_pnl"]
    assert sim.equity.iloc[-1] == pytest.approx(expected)
    assert np.prod(1 + sim.returns) == pytest.approx(expected)


def test_signal_reversal_closes_and_reopens_with_both_costs():
    d, signal = fixture(n=16)
    signal.iloc[14:] = -1
    sim = simulate_daily_stops(d, signal, .1, trail_multiple=None)
    assert len(sim.fills) == 3
    assert sim.closed_trades.iloc[0].exit_reason == "signal_reversal"
    assert sim.open_position["side"] == "SHORT"
    assert sim.fills.cost.sum() > sim.fills.cost.iloc[0] * 2


def test_extra_execution_lag_does_not_earn_intervening_gap():
    d, signal = fixture(n=16)
    d.iloc[14] = [150, 151, 149, 150]
    d.iloc[15] = [200, 201, 199, 200]
    sim = simulate_daily_stops(d, signal, 0, execution_lag=2, trail_multiple=None)
    assert sim.returns.iloc[14] == 0
    assert sim.fills.iloc[0].date == str(d.index[15].date())
    assert sim.fills.iloc[0].price == 200
    assert sim.open_position["initial_atr"] == 2


def test_target_gap_fill_is_conservative_limit_not_favorable_open():
    d, signal = fixture(n=16)
    d.iloc[15] = [120, 121, 119, 120]
    sim = simulate_daily_stops(d, signal, 0, take_profit_multiple=3, trail_multiple=None)
    assert sim.closed_trades.iloc[0].exit_price == 112
    assert sim.closed_trades.iloc[0].exit_reason == "target_gap_conservative"


def test_prefix_invariance_and_empty_warmup_behavior():
    d, signal = fixture(n=25)
    full = simulate_daily_stops(d, signal, .01)
    prefix = simulate_daily_stops(d.iloc[:18], signal.iloc[:18], .01)
    pd.testing.assert_series_equal(full.returns.iloc[:18], prefix.returns)
    short = simulate_daily_stops(d.iloc[:10], signal.iloc[:10], .01)
    assert short.fills.empty and short.open_position is None
    assert (short.returns == 0).all()


def test_invalid_signal_or_zero_lag_is_rejected():
    d, signal = fixture()
    with pytest.raises(ValueError, match="execution_lag"):
        simulate_daily_stops(d, signal, .1, execution_lag=0)
    signal.iloc[13] = .5
    with pytest.raises(ValueError, match="Signals"):
        simulate_daily_stops(d, signal, .1)
