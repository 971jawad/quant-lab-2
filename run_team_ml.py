"""Reproduce the trader, investor and machine-learning experiment."""
import argparse
import hashlib
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from qlab.evidence import block_uncertainty
from qlab.improvements import UNIVERSE, _asof_target
from qlab.production import COST, MARKETS, PERIODS_PER_YEAR, simulate_targets
from qlab.scorecard import equity_benchmark, score
from qlab.team_models import CANDIDATES, TRADER, INVESTOR, LEARNERS, TEAMS, signals, scaled_targets
from run_improvements import sign_randomized
from run_quant_lab2 import ROOT, build, read_market, write_json
from run_scorecards import pbo

AS_OF = pd.Timestamp("2026-12-04T18:00:00Z")  # cutoff is Dec 3 completed ET bars
START = pd.Timestamp("2017-01-01")
SPLIT = pd.Timestamp("2022-07-01")
RECENT = pd.Timestamp("2026-11-14")
BAND = .03
WINDOWS = {"development": (START, SPLIT), "reused": (SPLIT, RECENT),
           "recent": (RECENT, pd.Timestamp("2026-12-04"))}
COST_STRESS = {market: 2 * cost for market, cost in COST.items()}


def period(series, window):
    start, end = WINDOWS[window]
    return series.loc[(series.index >= start) & (series.index < end)]


def setup_signals(data, index):
    frames = signals(data, index)
    frames["fixed_momentum"] = pd.DataFrame({
        k: _asof_target(np.sign(data[k].close.pct_change(313)), index) for k in UNIVERSE
    }, index=index)
    active = pd.Series(index >= START, index=index)
    return {name: scaled_targets(data, frame.mul(active, axis=0))
            for name, frame in frames.items()}


def run(data, target, stress=False):
    return simulate_targets(data, target, rebalance_band=BAND, risk=True,
                            execution_lag=3 if stress else 2,
                            costs=COST_STRESS if stress else None)


def direction(data, sim, window):
    dates = sim.returns.index
    markets = sim.contributions.columns
    if sim.fills.empty:
        held = pd.DataFrame(0., index=dates, columns=markets)
    else:
        fills = sim.fills.assign(date=pd.to_datetime(sim.fills.date))
        held = fills.pivot_table(index="date", columns="market", values="units_after", aggfunc="last")
        held = held.reindex(index=dates, columns=markets).ffill().fillna(0.)
    opening = pd.DataFrame({k: data[k].open.reindex(dates) for k in markets})
    closing = pd.DataFrame({k: data[k].close.reindex(dates) for k in markets})
    sign = period(np.sign(closing - opening), window)
    tradable = sign.notna() & sign.ne(0)
    active = tradable & period(held, window).ne(0)
    correct = active & sign.eq(np.sign(period(held, window)))
    count = int(active.sum().sum())
    return {"correct": int(correct.sum().sum()), "scored": count,
            "coverage_pct": 100 * count / int(tradable.sum().sum()) if tradable.any().any() else None,
            "accuracy_pct": 100 * correct.sum().sum() / count if count else None,
            "always_long_pct": 100 * (active & sign.gt(0)).sum().sum() / count if count else None}


def eligible(metrics, returns):
    return (metrics["sharpe"] is not None and metrics["cagr_pct"] > 0 and
            metrics["max_dd_pct"] >= -20 and (returns.abs() > 1e-10).sum() >= 100)


def main(root, out):
    data = {name: read_market(root, name, AS_OF) for name in MARKETS}
    index = pd.DatetimeIndex(sorted(set().union(*(frame.index for frame in data.values()))))
    cutoff = index[index < SPLIT]
    dev_data = {name: frame.loc[frame.index < SPLIT] for name, frame in data.items()}
    dev_frames = setup_signals(dev_data, cutoff)
    dev = {}
    for name in CANDIDATES:
        returns = period(run(dev_data, dev_frames[name]).returns, "development")
        metrics = score(returns, None, PERIODS_PER_YEAR, len(CANDIDATES))
        if eligible(metrics, returns):
            dev[name] = metrics["sharpe"]
    chosen = max(dev, key=dev.get) if dev else None
    protocol = ROOT / "research/TEAM_ML_PROTOCOL.md"
    lock = {"candidate": chosen, "selection_sharpe": dev, "selected_from_2017_through": "2022-06-30",
            "protocol_sha256": hashlib.sha256(protocol.read_bytes()).hexdigest(),
            "input_commit": subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip(),
            "input_sha256": hashlib.sha256(pd.util.hash_pandas_object(
                pd.concat(data, names=["market","date"]), index=True).to_numpy().tobytes()).hexdigest()}
    write_json(out / "team-ml-selection.json", lock)
    print(f"Development choice locked: {chosen}", flush=True)

    frames = setup_signals(data, index)
    for name, frame in dev_frames.items():
        pd.testing.assert_frame_equal(frame, frames[name].loc[cutoff], atol=1e-10, rtol=1e-10)
    build(root=root, now=AS_OF)
    baseline = pd.read_csv(root / "artifacts/target_history.csv", index_col=0, parse_dates=True)
    frames["baseline"] = baseline.reindex(index).mul(pd.Series(index >= START, index=index), axis=0)
    es = equity_benchmark(data, index)
    stress_all, all_scores, sims, csv_rows = {}, {}, {}, []
    for name, target in frames.items():
        sim = run(data, target)
        stressed = run(data, target, stress=True)
        sims[name] = sim
        scores, stresses = {}, {}
        for window in WINDOWS:
            ret = period(sim.returns, window)
            metrics = score(ret, es, PERIODS_PER_YEAR, len(CANDIDATES), sim.fills)
            metrics["direction"] = direction(data, sim, window)
            scores[window] = metrics
            stresses[window] = score(period(stressed.returns, window), es, PERIODS_PER_YEAR, len(CANDIDATES))
            csv_rows.append({"policy": name, "window": window, **metrics["direction"],
                             **{k: v for k, v in metrics.items() if k != "direction"}})
        stress_all[name], all_scores[name] = stresses, scores

    dev_panel = pd.DataFrame({name: period(sims[name].returns, "development") for name in CANDIDATES})
    overfit = pbo(dev_panel)
    overfit["scope"] = "Development-only ten-block CSCV over the 13 tested alternatives."
    comp = {}
    if chosen:
        r = period(sims[chosen].returns, "reused")
        for name in ("fixed_momentum", "baseline"):
            uncertainty = block_uncertainty(r, period(sims[name].returns, "reused"))
            uncertainty["annual_mean_excess_pct"] = uncertainty.pop("annual_mean_excess_vs_momentum_pct")
            comp[name] = uncertainty
    randomization = {}
    if chosen:
        rng = np.random.default_rng(587)
        null = {window: [] for window in ("reused", "recent")}
        for _ in range(99):
            randomized = run(data, sign_randomized(frames[chosen], rng)).returns
            for window, values in null.items():
                values.append(float((1 + period(randomized, window)).prod() - 1))
        for window, values in null.items():
            actual = float((1 + period(sims[chosen].returns, window)).prod() - 1)
            randomization[window] = {
                "observed_return_pct": 100 * actual, "null_paths": len(values),
                "null_return_interval_pct": (100 * np.quantile(values, [.025, .975])).tolist(),
                "rank_p_value": (1 + sum(x >= actual for x in values)) / (len(values) + 1),
            }
    report = {"as_of": str(index[-1].date()), "lock": lock, "alternatives": len(CANDIDATES),
              "families": {"trader": TRADER, "investor": INVESTOR, "machine_learning": LEARNERS, "team": TEAMS},
              "pbo": overfit, "policies": all_scores, "stress": stress_all, "selected_uncertainty": comp,
              "selected_episode_coin_flip": randomization,
              "deployment": "Research candidates only. Paper strategy unchanged."}
    write_json(out / "team-ml.json", report)
    pd.DataFrame(csv_rows).to_csv(out / "team-ml-scorecard.csv", index=False)
    print("Completed policy study. PBO:", overfit["probability"], flush=True)
    for name, entry in all_scores.items():
        row = entry["reused"]
        print(name, row["sharpe"], row["cagr_pct"], row["max_dd_pct"], row["direction"]["accuracy_pct"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Detached worktree at the data commit")
    parser.add_argument("--out", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    main(args.root.resolve(), args.out.resolve())
