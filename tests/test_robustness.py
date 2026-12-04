import numpy as np
import pandas as pd
import pytest

from run_robustness_study import DOMINANCE_METRICS, conservative_kelly, dominance, drawdown_brake, equity_regimes, volatility_brake


@pytest.mark.parametrize("sizing, bounds", [
    (volatility_brake, (.60, 1.)),
    (conservative_kelly, (.50, 1.50)),
    (drawdown_brake, (.50, 1.)),
])
def test_sizing_uses_only_preceding_settled_returns(sizing, bounds):
    index = pd.bdate_range("2019-01-01", periods=900)
    returns = pd.Series(np.random.default_rng(9).normal(.001, .005, len(index)), index=index)
    changed = returns.copy()
    changed.iloc[800] = -.30
    expected = sizing(returns)
    actual = sizing(changed)
    pd.testing.assert_series_equal(actual.iloc[:801], expected.iloc[:801])
    assert actual.between(*bounds).all()


def test_regime_cannot_react_to_current_close():
    index = pd.bdate_range("2018-01-01", periods=330)
    price = pd.Series(np.linspace(100, 150, len(index)) + np.cos(np.arange(len(index))), index=index)
    changed = price.copy()
    changed.iloc[-2] /= 2
    calm, labels = equity_regimes(price, index)
    later_calm, later_labels = equity_regimes(changed, index)
    pd.testing.assert_series_equal(calm.iloc[:-1], later_calm.iloc[:-1])
    pd.testing.assert_series_equal(labels.iloc[:-1], later_labels.iloc[:-1])
    assert later_labels.iloc[-1] != labels.iloc[-1]


def test_dominance_requires_both_windows_and_every_metric():
    reference = {w: {"standard": dict.fromkeys(DOMINANCE_METRICS, 1.)} for w in ("development", "reused")}
    stronger = {w: {"standard": dict.fromkeys(DOMINANCE_METRICS, 1.1)} for w in reference}
    assert dominance(stronger, reference)["both"]
    stronger["reused"]["standard"]["max_dd_pct"] = None
    assert not dominance(stronger, reference)["both"]
    assert dominance(stronger, reference)["reused"]["missing"] == ["max_dd_pct"]
