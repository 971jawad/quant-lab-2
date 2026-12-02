import numpy as np
import pandas as pd
import pytest

from qlab.production import execution_schedule, simulate_targets


def bars(index, opens, closes=None):
    return pd.DataFrame({"open": opens, "close": opens if closes is None else closes}, index=index)


def test_delay_skips_one_real_open_in_each_market():
    dates = pd.date_range("2025-01-06", periods=5)
    data = {"A": bars(dates, [100.] * 5), "B": bars(dates[[0, 3, 4]], [100.] * 3)}
    targets = pd.DataFrame({"A": [1., .5, .4, .2, .3], "B": [1., .5, .4, .2, .3]}, index=dates)
    base = simulate_targets(data, targets, costs={"A": 0., "B": 0.})
    delayed = simulate_targets(data, targets, costs={"A": 0., "B": 0.}, execution_lag=2)
    # Thursday's B open normally receives Wednesday's close decision.
    assert base.fills.query("market == 'B'").iloc[0].target_exposure == .4
    # Under stress B must first skip that open. Friday executes Wed's decision.
    b_trade = delayed.fills.query("market == 'B'").iloc[0]
    assert b_trade.date == "2025-01-10" and b_trade.target_exposure == .4
    assert b_trade.units_after == pytest.approx(.004)
    assert delayed.fills.query("market == 'A'").iloc[0].date == "2025-01-08"
    assert delayed.next_targets.B == .2


def test_weekly_uses_first_market_open_of_iso_week():
    dates = pd.to_datetime(["2024-12-27", "2024-12-30", "2025-01-01", "2025-01-02", "2025-01-06"])
    # The market is closed on Monday so Wednesday is its first open of ISO week 1.
    d = bars(dates.delete(1), [100.] * 4)
    targets = pd.DataFrame({"ES": [0., .4, -.5, .8, 0.]}, index=dates)
    sim = simulate_targets({"ES": d}, targets, weekly=True, costs={"ES": 0})
    assert list(sim.fills.date) == ["2025-01-01", "2025-01-06"]
    assert list(sim.fills.target_exposure) == [.4, .8]


def test_weekly_policy_uses_originating_decision_and_halt_overrides():
    dates = pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"])
    d = bars(dates, [100., 100., 70., 70.], [100., 80., 70., 70.])
    targets = pd.DataFrame({"ES": [1., 1., 1., 1.]}, index=dates)
    sim = simulate_targets({"ES": d}, targets, weekly=True, rebalance_band=.5,
                           costs={"ES": .1}, risk=True)
    assert list(sim.fills.date) == ["2025-01-06", "2025-01-07"]
    assert list(sim.fills.units_after) == [.01, 0.]
    assert sim.returns.iloc[2] < -.12
    assert sim.halted and sim.next_targets.ES == 0.
    assert np.allclose(sim.contributions.sum(axis=1), sim.returns)


def test_buffer_is_unit_hold_and_never_suppresses_flip_or_flatten():
    dates = pd.date_range("2025-01-06", periods=6)
    d = bars(dates, [100.] * 6)
    target = pd.DataFrame({"ES": [.02, .03, -.01, -.02, 0., 0.]}, index=dates)
    sim = simulate_targets({"ES": d}, target, costs={"ES": 1}, rebalance_band=.05)
    # Enter, hold through small resize, flip, hold, exit with exact unit turnover.
    assert list(sim.fills.date) == ["2025-01-07", "2025-01-09", "2025-01-11"]
    assert (sim.fills.cost == sim.fills.units_per_initial_equity.abs()).all()
    assert (1 + sim.returns).prod() == pytest.approx(1 - sim.fills.cost.sum())
    assert list(np.sign(sim.fills.units_after)) == [1., -1., 0.]


def test_policy_series_follows_lagged_decision_including_missing_opens():
    dates = pd.date_range("2025-01-06", periods=6)
    d = bars(dates.delete(2), [100.] * 5)
    target = pd.DataFrame({"ES": [.3, .8, .32, .34, .36, .38]}, index=dates)
    band = pd.Series([0., 0., .5, 0., 0., 0.], index=dates)
    weeks = pd.Series([False, False, False, True, False, False], index=dates)
    sim = simulate_targets({"ES": d}, target, costs={"ES": 0},
                           rebalance_band=band, weekly=weeks, execution_lag=2)
    # Thursday uses Monday's .3; Friday originates at Wednesday's buffered
    # close; Saturday originates at Thursday's weekly-only close.
    assert list(sim.fills.date) == ["2025-01-09"]
    assert sim.fills.iloc[0].target_exposure == .3


def test_execution_schedule_rejects_future_or_fractional_lag():
    dates = pd.date_range("2025-01-06", periods=2)
    opening = np.ones((2, 1))
    for invalid in (0, -1, 1.5, True):
        with pytest.raises(ValueError):
            execution_schedule(dates, opening, invalid)
