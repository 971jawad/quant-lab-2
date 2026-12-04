"""Causal trader, investor and pooled ML signals for the preregistered study."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .improvements import UNIVERSE, _asof_target, apply_caps
from .production import LONG_ONLY, PERIODS_PER_YEAR, simulate_targets

TRADER = ("dual", "breakout", "pullback")
INVESTOR = ("slow", "equity_guard", "diversified_guard")
LEARNERS = ("logistic_1", "logistic_5", "boosted_1", "boosted_5")
TEAMS = ("team_rules", "team_all", "team_agreement")
CANDIDATES = TRADER + INVESTOR + LEARNERS + TEAMS
FEATURES = ["ret1", "ret5", "ret20", "ret60", "trend100", "trend200",
            "vol20", "vol60", "range20", "day_move", "gap_move", *UNIVERSE]


def channel_signal(bars):
    upper = bars.high.shift(1).rolling(55).max()
    lower = bars.low.shift(1).rolling(55).min()
    sell = bars.low.shift(1).rolling(20).min()
    cover = bars.high.shift(1).rolling(20).max()
    position, values = 0., []
    for close, hi, low, exit_long, exit_short in zip(bars.close, upper, lower, sell, cover):
        if close > hi:
            position = 1.
        elif close < low:
            position = -1.
        elif (position > 0 and close < exit_long) or (position < 0 and close > exit_short):
            position = 0.
        values.append(position)
    return pd.Series(values, index=bars.index)


def rule_signals(bars, market):
    close = bars.close
    guard = close > close.rolling(200).mean()
    trend = np.sign(close - close.rolling(100).mean())
    pullback = -np.sign(close.pct_change(3))
    return {
        "dual": (np.sign(close.pct_change(20)) + np.sign(close.pct_change(60))) / 2,
        "breakout": channel_signal(bars),
        "pullback": trend.where(trend == pullback, 0.),
        "slow": ((close > close.shift(126)).astype(float) + (close > close.shift(252)).astype(float)) / 2,
        "equity_guard": guard.astype(float) if market in LONG_ONLY else guard.astype(float) * 0.,
        "diversified_guard": guard.astype(float),
    }


def market_examples(bars, market, horizon):
    close = bars.close
    returns = close.pct_change()
    data = pd.DataFrame(index=bars.index)
    for n in (1, 5, 20, 60):
        data[f"ret{n}"] = close.pct_change(n)
    for n in (100, 200):
        data[f"trend{n}"] = close / close.rolling(n).mean() - 1
    for n in (20, 60):
        data[f"vol{n}"] = returns.rolling(n).std()
    data["range20"] = ((bars.high - bars.low) / close).rolling(20).mean()
    data["day_move"] = close / bars.open - 1
    data["gap_move"] = bars.open / close.shift(1) - 1
    data = data.clip(-1, 1)
    for name in UNIVERSE:
        data[name] = float(name == market)
    # The bar at t+2 opens the position. For five sessions, the closing
    # price at t+6 is the last known outcome. Labels remain missing at the tail.
    forward = close.shift(-(horizon + 1)) / bars.open.shift(-2) - 1
    data["outcome"] = (forward > 0).astype(float).where(forward.notna())
    data["outcome_date"] = bars.index.to_series().shift(-(horizon + 1))
    data["market"] = market
    return data.dropna(subset=FEATURES)


def fit_rows(panel, boundary):
    lower = boundary - pd.DateOffset(years=5)
    upper = boundary - pd.Timedelta(days=5)
    return panel.loc[(panel.index >= lower) & (panel.index < boundary) &
                     (panel.outcome_date < upper) & panel.outcome.notna()]


def make_model(name):
    if name.startswith("logistic"):
        return make_pipeline(StandardScaler(), LogisticRegression(C=.1, max_iter=250))
    if name.startswith("boosted"):
        return HistGradientBoostingClassifier(max_iter=60, max_leaf_nodes=7, min_samples_leaf=100,
                                              learning_rate=.05, l2_regularization=3.,
                                              early_stopping=False, random_state=42)
    raise ValueError(f"Unknown learner {name}")


def learned_signals(data, index):
    result = {}
    periods = index.to_period("Q")
    with threadpool_limits(limits=1):
        for horizon in (1, 5):
            panel = pd.concat([market_examples(data[k], k, horizon) for k in UNIVERSE]).sort_index()
            for family in ("logistic", "boosted"):
                name = f"{family}_{horizon}"
                scores = []
                for quarter in periods.unique():
                    if quarter.year < 2017:
                        continue
                    test = panel.loc[(panel.index >= quarter.start_time) & (panel.index <= quarter.end_time)]
                    train = fit_rows(panel, quarter.start_time)
                    if test.empty or len(train) < 500 or train.outcome.nunique() != 2:
                        continue
                    model = make_model(name)
                    model.fit(train[FEATURES], train.outcome)
                    signed = 2 * model.predict_proba(test[FEATURES])[:, 1] - 1
                    signal = (4 * np.sign(signed) * np.maximum(np.abs(signed) - .04, 0.)).clip(-1., 1.)
                    scores.append(pd.DataFrame({"market": test.market, "signal": signal}, index=test.index))
                combined = pd.concat(scores) if scores else pd.DataFrame(columns=["market", "signal"])
                result[name] = pd.DataFrame({
                    k: _asof_target(combined.loc[combined.market == k, "signal"], index)
                    if not combined.empty else np.zeros(len(index)) for k in UNIVERSE
                }, index=index)
    return result


def signals(data, index):
    rules = {market: rule_signals(data[market], market) for market in UNIVERSE}
    result = {name: pd.DataFrame({market: _asof_target(rules[market][name], index)
                                 for market in UNIVERSE}) for name in TRADER + INVESTOR}
    result.update(learned_signals(data, index))
    trader = sum(result[name] for name in TRADER) / len(TRADER)
    investor = sum(result[name] for name in INVESTOR) / len(INVESTOR)
    ml = sum(result[name] for name in LEARNERS) / len(LEARNERS)
    result["team_rules"] = (trader + investor) / 2
    result["team_all"] = (trader + investor + ml) / 3
    result["team_agreement"] = result["team_all"].where((trader + ml) * investor > 0, 0.)
    return result


def scaled_targets(data, signal):
    # Keep the signal horizon choices isolated from volatility and cost assumptions.
    estimates = {}
    for market in UNIVERSE:
        close = data[market].close
        risk = close.pct_change().rolling(60).std().replace(0, np.nan)
        leverage = (.08 / (np.sqrt(PERIODS_PER_YEAR) * risk)).clip(0., 3.)
        estimates[market] = _asof_target(leverage, signal.index)
    vol_weights = pd.DataFrame(estimates) / len(UNIVERSE)
    raw_targets = signal * vol_weights
    raw = simulate_targets(data, raw_targets, execution_lag=2, rebalance_band=.03).returns
    vol = raw.rolling(60).std().replace(0., np.nan) * np.sqrt(PERIODS_PER_YEAR)
    scale = (.08 / vol).clip(0., 2.).fillna(0.)
    return apply_caps(raw_targets.mul(scale, axis=0), capped=True)
