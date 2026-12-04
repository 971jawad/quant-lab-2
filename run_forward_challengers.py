"""Evaluate five frozen strategies and a causal annual selector."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from qlab.improvements import UNIVERSE, _asof_target, apply_caps
from qlab.production import PERIODS_PER_YEAR
from qlab.scorecard import equity_benchmark, score
from qlab.team_models import scaled_targets
from run_blend_study import run
from run_hybrid_compounding import START_CASH, compound, targets, validate_exposures
from run_improvements import sign_randomized
from run_quant_lab2 import ROOT, read_market, write_json
from run_robustness_study import INPUT_VERSION
from run_team_ml import AS_OF

PROTOCOL = ROOT / "research/FORWARD_CHALLENGER_PROTOCOL.md"
INCUMBENT = "kelly_brake"
SELECTOR = "annual_selector"
CANDIDATES = {
    INCUMBENT: "Half Kelly with volatility brake",
    "half_kelly": "Investor half Kelly",
    "equity_cap": "Half Kelly with 30% ES + MNQ cap",
    "slow_trend": "Six- and twelve-month trend",
    "trend_hybrid": "50/50 half Kelly brake and slow trend",
}
NAMES = {**CANDIDATES, SELECTOR: "Annual walk-forward selector"}
TRAIN_START = pd.Timestamp("2019-01-01")
EVAL_START = pd.Timestamp("2022-07-01")
RECENT_START = pd.Timestamp("2026-11-14")
INDEX_PAIR = ["ES", "MNQ"]
PREFIX_CUTS = (pd.Timestamp("2023-01-01"), pd.Timestamp("2025-01-01"))
SCENARIOS = {"standard": False, "stress": True}


def load_data(path, now):
    return {market: read_market(path, market, now) for market in UNIVERSE}


def target_frames(data, excluded=()):
    index = pd.DatetimeIndex(sorted(set().union(*(bars.index for bars in data.values()))))
    reference = targets(data, index, excluded)
    capped = reference[INCUMBENT].copy()
    index_exposure = capped[INDEX_PAIR].abs().sum(axis=1)
    capped[INDEX_PAIR] = capped[INDEX_PAIR].mul((.30 / index_exposure.clip(lower=.30)), axis=0)
    signals = {}
    for name, bars in data.items():
        six_month = bars.close.gt(bars.close.shift(126))
        twelve_month = bars.close.gt(bars.close.shift(252))
        trend = (six_month.astype(float) + twelve_month.astype(float)) / 2
        signals[name] = _asof_target(trend, index) if name not in excluded else 0.
    signal = pd.DataFrame(signals, index=index)
    signal.loc[index < "2017-01-01"] = 0.
    slow = scaled_targets(data, signal)
    frames = {
        INCUMBENT: reference[INCUMBENT],
        "half_kelly": reference["half_kelly"],
        "equity_cap": capped,
        "slow_trend": slow,
        "trend_hybrid": apply_caps((reference[INCUMBENT] + slow) / 2, capped=True),
    }
    validate_exposures(frames, excluded)
    assert capped[INDEX_PAIR].abs().sum(axis=1).le(.30 + 1e-12).all()
    return frames


def annual_selector(frames, settled_returns):
    """Choose on fixed dates using only older net candidate returns."""
    index = settled_returns.index
    boundaries = [EVAL_START, *pd.date_range("2023-01-01", index[-1], freq="YS")]
    result = frames[INCUMBENT].copy()
    folds = []
    for start in boundaries:
        if start > index[-1]:
            continue
        history = settled_returns.loc[(index >= TRAIN_START) & (index < start)].iloc[:-5]
        if len(history) < 30:
            raise ValueError(f"Insufficient eligible training data at {start.date()}")
        qualities = {name: compound(history[name]) for name in CANDIDATES}
        ranks = {
            name: value["calendar_cagr_pct"] / abs(value["decline_pct"])
            for name, value in qualities.items()
            if value["calendar_cagr_pct"] > 0 and -12 <= value["decline_pct"] < 0
        }
        choice = max(ranks, key=ranks.get) if ranks else INCUMBENT
        result.loc[start:] = frames[choice].loc[start:]
        folds.append({"decision_start": str(start.date()), "last_training_date": str(history.index[-1].date()),
                      "training_rows": len(history), "selected": choice, "qualifying_calmars": ranks})
    return result, folds


def simulate_policies(data, frames):
    standard = {name: run(data, frame) for name, frame in frames.items()}
    settled = pd.DataFrame({name: sim.returns for name, sim in standard.items()})
    selected, folds = annual_selector(frames, settled)
    all_frames = {**frames, SELECTOR: selected}
    standard[SELECTOR] = run(data, selected)
    return all_frames, standard, folds


def slice_window(values, window):
    if window == "development":
        return values.loc[(values.index >= TRAIN_START) & (values.index < EVAL_START)]
    if window == "recent":
        return values.loc[values.index >= RECENT_START]
    return values.loc[values.index >= EVAL_START]


def directions(data, simulation):
    index = simulation.returns.index
    held = pd.DataFrame(0., index=index, columns=list(data))
    if not simulation.fills.empty:
        fills = simulation.fills.assign(date=pd.to_datetime(simulation.fills.date))
        held = fills.pivot(index="date", columns="market", values="units_after")
        held = held.reindex(index=index, columns=list(data)).ffill().fillna(0.)
    signs = pd.DataFrame({name: np.sign(bars.close - bars.open).reindex(index)
                          for name, bars in data.items()})
    tradeable = signs.notna() & signs.ne(0.)
    active = tradeable & held.ne(0.)
    return pd.DataFrame({"tradeable": tradeable.sum(axis=1), "scored": active.sum(axis=1),
                         "correct": (active & signs.eq(np.sign(held))).sum(axis=1),
                         "always_long": (active & signs.gt(0.)).sum(axis=1)})


def score_window(simulation, benchmark, directional, window):
    returns = slice_window(simulation.returns, window)
    values = score(returns, benchmark, PERIODS_PER_YEAR, len(NAMES), simulation.fills)
    compounding = compound(returns)
    cagr = compounding["calendar_cagr_pct"]
    decline = compounding["decline_pct"]
    hits = slice_window(directional, window).sum()
    values.update(calendar_cagr_pct=cagr, ending_equity=compounding["ending_equity"],
                  calendar_calmar=cagr / -decline if cagr is not None and decline < 0 else None,
                  worst_session_pct=100 * returns.min(), win_day_pct=100 * returns.gt(0).mean(),
                  direction_correct=hits.correct, direction_scored=hits.scored,
                  direction_accuracy_pct=100 * hits.correct / hits.scored if hits.scored else None,
                  direction_always_long_pct=100 * hits.always_long / hits.scored if hits.scored else None,
                  direction_coverage_pct=100 * hits.scored / hits.tradeable if hits.tradeable else None)
    return values


def paired_paths(returns, block_length, paths=5000):
    values = returns.to_numpy()
    days = len(values)
    if block_length < 1 or days < block_length or not np.isfinite(values).all() or (values <= -1).any():
        raise ValueError("Invalid aligned returns or bootstrap block length")
    rng = np.random.default_rng(202600 + block_length)
    blocks = (days + block_length - 1) // block_length
    starts = rng.integers(days, size=(paths, blocks, 1))
    indices = ((starts + np.arange(block_length)) % days).reshape(paths, -1)[:, :days]
    terminals, drawdowns = {}, {}
    for name in returns:
        equity = (1 + returns[name].to_numpy()[indices]).cumprod(axis=1)
        peak = np.maximum.accumulate(np.maximum(equity, 1.), axis=1)
        terminals[name] = equity[:, -1] * START_CASH
        drawdowns[name] = 100 * (1 - (equity / peak).min(axis=1))
    incumbent = terminals[INCUMBENT]
    return {
        name: {
            "paths": paths, "block_sessions": block_length,
            "equity_p05": np.quantile(end, .05), "equity_median": np.median(end),
            "equity_p95": np.quantile(end, .95),
            "drawdown_median_pct": np.median(drawdowns[name]),
            "drawdown_p95_pct": np.quantile(drawdowns[name], .95),
            "drawdown_over_10_pct_paths": 100 * np.mean(drawdowns[name] > 10),
            "loss_pct_paths": 100 * np.mean(end < START_CASH),
            "beats_incumbent_pct_paths": 100 * np.mean(end > incumbent + 1e-8) if name != INCUMBENT else None,
            "paired_equity_diff_p025": np.quantile(end - incumbent, .025),
            "paired_equity_diff_p975": np.quantile(end - incumbent, .975),
        }
        for name, end in terminals.items()
    }


def directional_null(task):
    name, data, frame, returns, seed = task
    rng = np.random.default_rng(seed)
    actual = compound(slice_window(returns, "evaluation"))["ending_equity"]
    null = [compound(slice_window(run(data, sign_randomized(frame, rng)).returns,
                                  "evaluation"))["ending_equity"] for _ in range(99)]
    return name, {"paths": len(null), "rank_p": (1 + sum(end >= actual for end in null)) / (len(null) + 1),
                  "equity_p025": np.quantile(null, .025), "equity_p975": np.quantile(null, .975)}


def main(input_root, output):
    commit = subprocess.check_output(["git", "-C", input_root, "rev-parse", "HEAD"], text=True).strip()
    if commit != INPUT_VERSION or subprocess.run(
            ["git", "-C", input_root, "diff", "--quiet", "HEAD", "--", "data"], check=False).returncode != 0:
        raise ValueError("Expected the committed f6a5efe price snapshot")
    data = load_data(input_root, AS_OF)
    frames, standard, folds = simulate_policies(data, target_frames(data))
    for cutoff in PREFIX_CUTS:
        prefix = {name: bars.loc[bars.index < cutoff] for name, bars in data.items()}
        prefix_frames, prefix_sims, prefix_folds = simulate_policies(prefix, target_frames(prefix))
        assert prefix_folds == [fold for fold in folds if pd.Timestamp(fold["decision_start"]) < cutoff]
        for name in NAMES:
            pd.testing.assert_frame_equal(prefix_frames[name], frames[name].loc[:prefix_frames[name].index[-1]])
            pd.testing.assert_series_equal(prefix_sims[name].returns,
                                           standard[name].returns.loc[prefix_sims[name].returns.index])
        print(f"Prefix audit passed through {cutoff.date()} (exclusive)", flush=True)
    benchmark = equity_benchmark(data, frames[INCUMBENT].index)
    scenarios = {"standard": standard, "stress": {name: run(data, frame, stress=True)
                                                   for name, frame in frames.items()}}
    scores, bootstrap = {}, {}
    for mode, simulations in scenarios.items():
        scores[mode] = {}
        for name, sim in simulations.items():
            directional = directions(data, sim)
            scores[mode][name] = {w: score_window(sim, benchmark, directional, w)
                                  for w in ("development", "evaluation", "recent")}
        paired = slice_window(pd.DataFrame({name: sim.returns for name, sim in simulations.items()}), "evaluation")
        bootstrap[mode] = {length: paired_paths(paired, length) for length in (10, 30)}
        print(f"Completed {mode} scorecard and Monte Carlo", flush=True)
    _, without_pair, excluded_folds = simulate_policies(data, target_frames(data, excluded=tuple(INDEX_PAIR)))
    sensitivity = {
        name: score_window(sim, benchmark, directions(data, sim), "evaluation") for name, sim in without_pair.items()
    }
    tasks = [(name, data, frame, standard[name].returns, 202660 + i)
             for i, (name, frame) in enumerate(frames.items())]
    with ProcessPoolExecutor(max_workers=4) as pool:
        controls = dict(pool.map(directional_null, tasks))
    print("Completed 99 randomized directional paths per policy", flush=True)
    result = {"input_commit": commit, "protocol_sha256": hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
              "names": NAMES, "folds": folds, "excluded_pair_folds": excluded_folds, "scores": scores,
              "monte_carlo": bootstrap, "without_es_mnq": sensitivity, "directional_null": controls,
              "prefix_cutoffs": [str(cut.date()) for cut in PREFIX_CUTS]}
    write_json(output / "forward-study.json", result)
    rows = [{"scenario": mode, "policy": name, "period": window, **metrics}
            for mode, policies in scores.items() for name, periods in policies.items()
            for window, metrics in periods.items()]
    pd.DataFrame(rows).to_csv(output / "forward-scorecard.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "docs")
    options = parser.parse_args()
    main(options.input.resolve(), options.out.resolve())
