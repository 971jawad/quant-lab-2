"""Fixed candidates from research/IMPROVEMENT_PROTOCOL.md.

This module generates causal close-time targets. The execution engine owns
next-open fills, weekly execution, buffers, transaction costs and risk halts.
No candidate is selected here using an evaluation-period result.
"""
import numpy as np
import pandas as pd

from .production import LONG_ONLY, PERIODS_PER_YEAR, simulate_targets

UNIVERSE = ("XAUUSD", "MNQ", "ES", "EURUSD", "USDJPY", "JPXJPY")
CANDIDATES = ("multispeed", "buffered", "weekly", "capped", "smooth", "pullback_mix")
LOOKBACKS = (40, 80, 160, 240)
TRAINING_START = pd.Timestamp("2013-03-29")
MAX_SOURCE_AGE_DAYS = 10


def policy(name):
    """Execution policy; targets alone must not fake weekly trading or buffers."""
    if name not in CANDIDATES:
        raise ValueError(f"Unknown candidate: {name}")
    return {"rebalance_band": .05 if name in ("buffered", "capped", "smooth", "pullback_mix") else 0.,
            "weekly": name == "weekly"}


def pullback_signal(data):
    """Close-only signal; maximum five following open-to-open held sessions."""
    fast = data.close.rolling(5).mean()
    slow = data.close.rolling(200).mean()
    age, values = 0, []
    for close, mean5, mean200 in zip(data.close, fast, slow):
        if age:
            age = 0 if close > mean5 or age >= 5 else age + 1
        elif close < mean5 and close > mean200:
            age = 1
        values.append(float(age > 0))
    return pd.Series(values, index=data.index)


def _asof_target(series, index):
    """Carry ordinary holiday/weekend targets, but expire an absent source."""
    union = series.index.union(index).sort_values()
    aligned = series.reindex(union).ffill().reindex(index).fillna(0.)
    observed = pd.Series(series.index, index=series.index)
    observed = observed.reindex(union).ffill().reindex(index)
    age = (index.to_series(index=index) - observed).dt.days
    return aligned.where(age <= MAX_SOURCE_AGE_DAYS, 0.)


def apply_caps(targets, capped=False):
    targets = targets.copy()
    gross_cap = 1.2 if capped else 2.
    if capped:
        targets = targets.clip(-.35, .35)
        equities = [name for name in UNIVERSE if name in LONG_ONLY and name in targets]
        equity_gross = targets[equities].abs().sum(axis=1)
        scale = (.6 / equity_gross.replace(0., np.nan)).clip(upper=1.).fillna(1.)
        targets[equities] = targets[equities].mul(scale, axis=0)
    gross = targets.abs().sum(axis=1)
    scale = (gross_cap / gross.replace(0., np.nan)).clip(upper=1.).fillna(1.)
    return targets.mul(scale, axis=0)


def candidate_targets(data, index, name):
    """Produce close-time targets using only information at or before each row."""
    if name not in CANDIDATES:
        raise ValueError(f"Unknown candidate: {name}")
    index = pd.DatetimeIndex(index)
    if index.empty or index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError("Target index must be nonempty, unique and increasing")
    missing = set(UNIVERSE) - data.keys()
    if missing:
        raise ValueError(f"Missing required candidate markets: {sorted(missing)}")
    targets = pd.DataFrame(0., index=index, columns=UNIVERSE)
    pullbacks = targets.copy()
    for market in UNIVERSE:
        bars = data[market].loc[data[market].index <= index[-1]]
        if bars.empty:
            continue
        returns = bars.close.pct_change(fill_method=None)
        vol60 = returns.rolling(60).std()
        vol = pd.concat([returns.rolling(20).std(), vol60], axis=1).max(axis=1)
        leverage = (.10 / np.sqrt(PERIODS_PER_YEAR) / vol.replace(0., np.nan)).clip(0., 3.).fillna(0.)
        if name == "smooth":
            fast = bars.close.ewm(span=50, adjust=False).mean()
            slow = bars.close.ewm(span=200, adjust=False).mean()
            signal = ((fast - slow) / (bars.close * vol60 * np.sqrt(60))).clip(-1., 1.).fillna(0.)
        else:
            signals = pd.concat([np.sign(bars.close.pct_change(lb, fill_method=None)) for lb in LOOKBACKS], axis=1)
            signal = signals.mean(axis=1).fillna(0.)
        # Every component has its complete lookback before it can contribute.
        signal.iloc[:max(LOOKBACKS)] = 0.
        if market in LONG_ONLY:
            signal = signal.clip(lower=0.)
        targets[market] = _asof_target(signal * leverage / len(UNIVERSE), index)
        if market in ("ES", "MNQ"):
            pullbacks[market] = _asof_target(pullback_signal(bars) * leverage / 2., index)
    if name == "pullback_mix":
        targets = .8 * targets + .2 * pullbacks
    # The preliminary, daily-rebalanced book is a common risk estimator for the
    # first three execution-policy ablations. Their actual fills, costs and
    # risk state are measured later using policy(name). It does not assume
    # closes were executable or multiply a same-day signal by that day's return.
    raw = simulate_targets(data, targets).returns
    volatility = raw.rolling(20).std() * np.sqrt(PERIODS_PER_YEAR)
    overlay = (.10 / volatility.replace(0., np.nan)).clip(0., 2.).fillna(0.)
    targets = targets.mul(overlay, axis=0)
    return apply_caps(targets, name in ("capped", "smooth", "pullback_mix"))


def choose_candidate(training_returns):
    """Rank Sharpe/Calmar on the supplied past only; fixed ordering breaks ties."""
    scores = {}
    for name in CANDIDATES:
        if name not in training_returns:
            continue
        returns = pd.Series(training_returns[name]).dropna()
        if returns.empty:
            continue
        if not isinstance(returns.index, pd.DatetimeIndex):
            raise ValueError("Training returns require a dated index")
        if returns.index.has_duplicates or not returns.index.is_monotonic_increasing:
            raise ValueError("Training return dates must be unique and increasing")
        if not np.isfinite(returns).all() or (returns <= -1.).any():
            raise ValueError("Invalid training returns")
        # Three years is a calendar requirement, not 900 tightly packed rows.
        if len(returns) < 3 * 252 or (returns.index[-1] - returns.index[0]).days < 1095:
            continue
        equity = (1. + returns).cumprod()
        cagr = equity.iloc[-1] ** (PERIODS_PER_YEAR / len(returns)) - 1.
        drawdown = (equity / equity.cummax().clip(lower=1.) - 1.).min()
        if cagr <= 0. or drawdown < -.25:
            continue
        scores[name] = {"sharpe": returns.mean() / (returns.std() + 1e-12) * np.sqrt(PERIODS_PER_YEAR),
                        "calmar": cagr / max(abs(drawdown), 1e-12)}
    if not scores:
        return None
    frame = pd.DataFrame(scores).T
    ranks = frame.rank(pct=True, method="average").mean(axis=1)
    return str(ranks.idxmax())


def walk_forward_targets(frames, returns, index, first_year=2017, last_year=2021):
    """Annual anchored selection, with continuous inventory delegated to one sim.

    Selection is recorded at the first observed close of each test year, using
    only returns strictly before January 1. Execution follows that close. This
    avoids retrospectively moving a decision to a prior-year bar based on later
    knowledge of missing sessions. Appending future rows cannot rewrite a past
    decision or target. Between-year positions and costs must be simulated once
    on this complete target path, never spliced from separate return paths.
    """
    index = pd.DatetimeIndex(index)
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError("Walk-forward dates must be unique and increasing")
    target = pd.DataFrame(0., index=index, columns=UNIVERSE)
    bands = pd.Series(0., index=index)
    weekly = pd.Series(False, index=index)
    folds = []
    for year in range(first_year, last_year + 1):
        boundary = pd.Timestamp(f"{year}-01-01")
        end = pd.Timestamp(f"{year + 1}-01-01")
        test_dates = index[(index >= boundary) & (index < end)]
        if test_dates.empty:
            continue
        decision = test_dates[0]
        past = {name: series.loc[(series.index >= TRAINING_START) & (series.index < boundary)]
                for name, series in returns.items()}
        chosen = choose_candidate(past)
        mask = (index >= decision) & (index < end)
        if chosen:
            if chosen not in frames:
                raise ValueError(f"No target path for selected candidate {chosen}")
            selected_targets = frames[chosen].reindex(index).loc[mask, list(UNIVERSE)]
            if not np.isfinite(selected_targets.to_numpy(dtype=float)).all():
                raise ValueError(f"Incomplete/nonfinite target path for {chosen}")
            target.loc[mask] = selected_targets
            bands.loc[mask] = policy(chosen)["rebalance_band"]
            weekly.loc[mask] = policy(chosen)["weekly"]
        available_ends = [series.index[-1] for series in past.values() if not series.empty]
        folds.append({"year": year, "decision_date": str(decision.date()),
                      "selected": chosen or "CASH",
                      "training_end": str(max(available_ends).date()) if available_ends else None,
                      "test_start": str(boundary.date()), "test_end_exclusive": str(end.date()),
                      "execution": "First available open after the first observed test-year close"})
    return target, bands, weekly, folds
