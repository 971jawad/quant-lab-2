import numpy as np
import pandas as pd
import pytest

from qlab.improvements import (CANDIDATES, UNIVERSE, apply_caps,
                               candidate_targets, choose_candidate, policy,
                               pullback_signal, walk_forward_targets)


def synthetic_markets(n=520):
    index = pd.date_range("2010-01-01", periods=n, freq="B")
    rng = np.random.default_rng(81)
    scales = {"XAUUSD": 1500., "MNQ": 12000., "ES": 4000.,
              "EURUSD": 1.1, "USDJPY": 120., "JPXJPY": 25000.}
    data = {}
    for market in UNIVERSE:
        close = scales[market] * np.exp(np.cumsum(rng.normal(.0002, .008, n)))
        opening = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0., .002, n))
        data[market] = pd.DataFrame({"open": opening, "close": close,
                                     "high": np.maximum(opening, close) * 1.002,
                                     "low": np.minimum(opening, close) * .998}, index=index)
    return data, index


@pytest.mark.parametrize("name", CANDIDATES)
def test_candidates_do_not_change_when_future_prices_arrive(name):
    data, index = synthetic_markets()
    full = candidate_targets(data, index, name)
    prefix = candidate_targets({k: v.iloc[:430] for k, v in data.items()}, index[:430], name)
    pd.testing.assert_frame_equal(full.iloc[:430], prefix)
    assert np.isfinite(full).all().all()
    assert (full[["MNQ", "ES", "JPXJPY"]] >= 0).all().all()


def test_hard_concentration_and_gross_caps():
    frame = pd.DataFrame([[1., 2., 2., -2., -2., 2.]], columns=UNIVERSE)
    capped = apply_caps(frame, capped=True)
    assert capped.abs().max().max() <= .35 + 1e-12
    assert capped[["MNQ", "ES", "JPXJPY"]].abs().sum(axis=1).max() <= .6 + 1e-12
    assert capped.abs().sum(axis=1).max() <= 1.2 + 1e-12


def test_dead_price_source_expires_without_inventing_fills():
    data, index = synthetic_markets()
    market = "XAUUSD"
    data[market] = data[market].iloc[:430]
    target = candidate_targets(data, index, "multispeed")
    expired = index > data[market].index[-1] + pd.Timedelta(days=10)
    assert (target.loc[expired, market] == 0).all()


def test_weekly_and_buffered_have_identical_decision_targets_but_distinct_policies():
    data, index = synthetic_markets(n=350)
    normal = candidate_targets(data, index, "multispeed")
    pd.testing.assert_frame_equal(normal, candidate_targets(data, index, "weekly"))
    pd.testing.assert_frame_equal(normal, candidate_targets(data, index, "buffered"))
    assert policy("weekly") == {"rebalance_band": 0., "weekly": True}
    assert policy("buffered") == {"rebalance_band": .05, "weekly": False}


def test_pullback_holds_no_more_than_five_decision_sessions():
    # An established uptrend followed by a persistent pullback. The gate can
    # reenter after an exit, but each uninterrupted run must remain bounded.
    close = np.r_[np.linspace(50, 150, 240), np.linspace(140, 130, 25)]
    data = pd.DataFrame({"close": close}, index=pd.date_range("2015-01-01", periods=len(close)))
    signal = pullback_signal(data)
    assert signal.max() == 1
    runs = signal.groupby((signal != signal.shift()).cumsum()).sum()
    assert runs.max() <= 5
    assert (signal.iloc[:199] == 0).all()


def training_returns():
    index = pd.date_range("2013-03-29", "2021-12-31", freq="B")
    rng = np.random.default_rng(4)
    noise = rng.normal(0., .002, len(index))
    return {name: pd.Series(noise + .0002 + i * .00002, index=index)
            for i, name in enumerate(CANDIDATES)}


def test_selection_requires_three_calendar_years_and_falls_back_to_cash():
    index = pd.date_range("2015-01-01", periods=950, freq="D")
    assert choose_candidate({"multispeed": pd.Series(.001, index=index)}) is None
    negative = {name: -series.abs() for name, series in training_returns().items()}
    assert choose_candidate(negative) is None


def test_initial_loss_counts_in_selection_drawdown():
    index = pd.date_range("2013-03-29", "2017-01-01", freq="B")
    series = pd.Series(.002, index=index)
    series.iloc[0] = -.26
    assert choose_candidate({"multispeed": series}) is None


def test_annual_selector_does_not_use_test_year_returns():
    returns = training_returns()
    index = returns["multispeed"].index
    frames = {name: pd.DataFrame(.1 + i / 100, index=index, columns=UNIVERSE)
              for i, name in enumerate(CANDIDATES)}
    expected = walk_forward_targets(frames, returns, index, first_year=2017, last_year=2017)
    changed = {k: v.copy() for k, v in returns.items()}
    changed["multispeed"].loc["2017":] = .5
    actual = walk_forward_targets(frames, changed, index, first_year=2017, last_year=2017)
    pd.testing.assert_frame_equal(expected[0], actual[0])
    assert expected[3] == actual[3]
    assert pd.Timestamp(actual[3][0]["training_end"]) < pd.Timestamp("2017-01-01")


def test_annual_target_stitch_is_prefix_invariant_and_preserves_execution_policies():
    returns = training_returns()
    index = returns["multispeed"].index
    frames = {name: pd.DataFrame(.1 + i / 100, index=index, columns=UNIVERSE)
              for i, name in enumerate(CANDIDATES)}
    full = walk_forward_targets(frames, returns, index)
    for end in ("2016-12-30", "2017-01-02", "2018-07-19", "2020-12-31"):
        prefix_index = index[index <= end]
        prefix = walk_forward_targets(frames, returns, prefix_index)
        for column in range(3):
            expected = full[column].reindex(prefix_index)
            if column == 0:
                pd.testing.assert_frame_equal(expected, prefix[column])
            else:
                pd.testing.assert_series_equal(expected, prefix[column])
    assert full[3][0]["selected"] in CANDIDATES


def test_missing_selected_target_cannot_silently_turn_into_cash():
    returns = training_returns()
    index = returns["multispeed"].index
    frames = {name: pd.DataFrame(.1, index=index, columns=UNIVERSE)
              for name in CANDIDATES}
    chosen = choose_candidate({k: v.loc[v.index < "2017-01-01"] for k, v in returns.items()})
    frames[chosen] = frames[chosen].drop(index[index >= "2017-01-01"][0])
    with pytest.raises(ValueError, match="Incomplete/nonfinite"):
        walk_forward_targets(frames, returns, index, first_year=2017, last_year=2017)
