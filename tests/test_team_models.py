import numpy as np
import pandas as pd

from qlab.team_models import FEATURES, channel_signal, fit_rows, market_examples


def fixture_bars():
    index = pd.date_range("2018-01-01", periods=420, freq="B")
    close = pd.Series(100 * np.exp(np.cumsum(.0002 + .01 * np.sin(np.arange(len(index))))), index=index)
    opening = close.shift().fillna(close.iloc[0]) * 1.002
    return pd.DataFrame({"open": opening, "close": close,
                         "high": pd.concat([opening, close], axis=1).max(axis=1) + .1,
                         "low": pd.concat([opening, close], axis=1).min(axis=1) - .1})


def test_labels_use_second_market_open_and_purge_unmatured_outcomes():
    bars = fixture_bars()
    examples = market_examples(bars, "EURUSD", 5)
    date = bars.index[230]
    assert examples.loc[date, "outcome_date"] == bars.index[236]
    assert examples.loc[date, "outcome"] == float(bars.close.iloc[236] > bars.open.iloc[232])
    assert examples.iloc[-6:].outcome.isna().all()
    boundary = bars.index[234]
    train = fit_rows(examples, boundary)
    assert not train.empty
    assert date not in train.index
    assert (train.outcome_date < boundary - pd.Timedelta(days=5)).all()


def test_future_changes_do_not_change_observed_features_or_breakout():
    bars = fixture_bars()
    decision = bars.index[260]
    changed = bars.copy()
    changed.loc[changed.index > decision] *= 1.3
    before = market_examples(bars, "ES", 1)
    after = market_examples(changed, "ES", 1)
    pd.testing.assert_frame_equal(before.loc[:decision, FEATURES], after.loc[:decision, FEATURES])
    pd.testing.assert_series_equal(channel_signal(bars).loc[:decision], channel_signal(changed).loc[:decision])
