"""Fixed allocation and risk experiments on the Quant Lab 2 frozen history."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from qlab.evidence import block_uncertainty
from qlab.improvements import _asof_target, apply_caps
from qlab.production import LONG_ONLY, MARKETS, PERIODS_PER_YEAR
from qlab.scorecard import equity_benchmark, score
from qlab.team_models import scaled_targets
from run_blend_study import build_targets, run
from run_improvements import sign_randomized
from run_kelly_study import WINDOWS, window
from run_quant_lab2 import ROOT, read_market, write_json
from run_scorecards import pbo
from run_team_ml import AS_OF, direction

INPUT_VERSION = "f6a5efe36fd3d923a6d7535b0a6e4f065f8c2b95"
REFERENCES = {
    "investor": "Investor guard",
    "fixed_125": "Investor fixed 1.25×",
    "long_only_75_25": "Long-only 75/25 blend",
    "investor_half_kelly": "Investor half Kelly",
    "blend_half_kelly": "Signed blend half Kelly",
}
CANDIDATES = {
    "volatility_brake": "Volatility brake",
    "equity_cap": "Equity concentration cap",
    "shrunken_kelly": "Shrunken Kelly",
    "drawdown_brake": "Drawdown brake",
    "regime_overlay": "Regime overlay",
    "blend_brake": "Blend volatility brake",
}
SELECTION_METRICS = ("cagr_pct", "max_dd_pct", "sharpe", "sortino", "calmar", "treynor_es")
DOMINANCE_METRICS = (*SELECTION_METRICS, "dsr_4572", "daily_profit_factor", "closed_cycle_profit_factor",
                     "t_hac20", "direction_accuracy_pct", "coin_flip_score")


def volatility_brake(returns):
    past = returns.shift()
    fast = past.rolling(21).std().replace(0., np.nan)
    slow = past.rolling(126).std().replace(0., np.nan)
    return np.sqrt(slow / fast).clip(.60, 1.).fillna(1.)


def conservative_kelly(returns):
    past = returns.shift().rolling(756)
    sigma = past.std()
    mean = (past.mean() - sigma / np.sqrt(756)).clip(lower=0.)
    variance = sigma.pow(2).clip(lower=.08**2 / PERIODS_PER_YEAR)
    return (.125 * mean / variance).clip(.50, 1.50).fillna(1.)


def drawdown_brake(returns):
    settled_equity = (1. + returns).cumprod().shift()
    drawdown = 1. - settled_equity / settled_equity.rolling(252).max()
    return (1. - .5 * ((drawdown - .02) / .06).clip(0., 1.)).fillna(1.)


def equity_regimes(es, index):
    rets = es.pct_change(fill_method=None)
    vols = rets.rolling(21).std() / rets.rolling(126).std().replace(0., np.nan)
    trend = es / es.rolling(200).mean() - 1.
    # Use the preceding portfolio close for both classification and decisions.
    calm = _asof_target((vols.le(1.25) & vols.notna()).astype(float), index).shift().fillna(0.).gt(0)
    up = _asof_target((trend.gt(0.) & trend.notna()).astype(float), index).shift().fillna(0.).gt(0)
    known = _asof_target((trend.notna() & vols.notna()).astype(float), index).shift().fillna(0.).gt(0)
    labels = pd.Series("Unavailable", index=index)
    for above in (True, False):
        for low_vol in (True, False):
            labels.loc[known & up.eq(above) & calm.eq(low_vol)] = (
                ("Above 200-day trend" if above else "Below 200-day trend") +
                (" · calmer" if low_vol else " · elevated volatility"))
    return calm, labels


def portfolios(data, index):
    _, signals, previous = build_targets(data, index)
    frames = {k: previous[k] for k in REFERENCES if k != "fixed_125"}
    guard = frames["investor"]
    blend = frames["long_only_75_25"]
    investor_returns = run(data, guard).returns
    blend_returns = run(data, blend).returns
    frames["fixed_125"] = apply_caps(guard * 1.25, capped=True)

    concentrated = frames["fixed_125"].copy()
    members = [market for market in concentrated if market in LONG_ONLY]
    gross = concentrated[members].abs().sum(axis=1).replace(0., np.nan)
    concentrated[members] = concentrated[members].mul((.35 / gross).clip(upper=1.).fillna(1.), axis=0)
    calm, regimes = equity_regimes(data["ES"].close, index)
    regime_signal = signals["long_only_75_25"].where(calm, signals["investor"], axis=0)
    active = pd.Series(index >= pd.Timestamp("2017-01-01"), index=index)

    frames.update({
        "equity_cap": concentrated,
        "volatility_brake": apply_caps(guard.mul(1.25 * volatility_brake(investor_returns), axis=0), capped=True),
        "shrunken_kelly": apply_caps(guard.mul(conservative_kelly(investor_returns), axis=0), capped=True),
        "drawdown_brake": apply_caps(guard.mul(1.25 * drawdown_brake(investor_returns), axis=0), capped=True),
        "regime_overlay": scaled_targets(data, regime_signal.mul(active, axis=0)),
        "blend_brake": apply_caps(blend.mul(1.25 * volatility_brake(blend_returns), axis=0), capped=True),
    })
    return frames, regimes


def selection(panel, reference):
    eligible = []
    for name in CANDIDATES:
        r = panel[name]
        s = score(r, reference, PERIODS_PER_YEAR, len(CANDIDATES))
        if (all(s[k] is not None for k in SELECTION_METRICS) and s["cagr_pct"] > 0
                and s["max_dd_pct"] >= -12 and r.abs().gt(1e-10).sum() >= 100):
            eligible.append({"name": name, **{metric: s[metric] for metric in SELECTION_METRICS}})
    if not eligible:
        return "investor", {}
    table = pd.DataFrame(eligible).set_index("name")
    table["mean_rank"] = table.rank(ascending=False, method="average").mean(axis=1)
    table = table.sort_values(["mean_rank", "sharpe"], ascending=[True, False], kind="stable")
    return table.index[0], table.to_dict(orient="index")


def walk_forward_targets(frames, returns, benchmark):
    schedule = pd.to_datetime(["2022-07-01", *[f"{year}-01-01" for year in range(2023, 2027)]])
    targets = frames["investor"].copy()
    folds = []
    for i, boundary in enumerate(schedule):
        history = returns.loc[(returns.index >= "2019-01-01") & (returns.index < boundary)]
        chosen, _ = selection(history, benchmark)
        end = schedule[i+1] if i+1 < len(schedule) else returns.index[-1] + pd.Timedelta(days=1)
        mask = (targets.index >= boundary) & (targets.index < end)
        targets.loc[mask] = frames[chosen].loc[mask]
        folds.append({"start_decision": str(boundary.date()), "end_exclusive": str(end.date()),
                      "last_training_return": str(history.index[-1].date()), "policy": chosen})
    return targets, folds


def coin_flip(args):
    name, data, targets, observed, seed = args
    rng = np.random.default_rng(seed)
    comparison = {w: [] for w in WINDOWS}
    for _ in range(99):
        r = run(data, sign_randomized(targets, rng)).returns
        for w in WINDOWS:
            comparison[w].append(float((1 + window(r, w)).prod() - 1))
    results = {}
    for w, values in comparison.items():
        actual = float((1 + window(observed, w)).prod() - 1)
        results[w] = {"paths": len(values), "rank_p": (1 + sum(value >= actual for value in values)) / (len(values)+1),
                      "null_95_interval_pct": (100 * np.quantile(values, [.025, .975])).tolist()}
    return name, results


def metrics(data, sim, target, benchmark, w):
    r = window(sim.returns, w)
    s = score(r, benchmark, PERIODS_PER_YEAR, len(CANDIDATES), sim.fills)
    actual = direction(data, sim, w)
    s.update(direction_accuracy_pct=actual["accuracy_pct"], direction_always_long_pct=actual["always_long_pct"],
             direction_coverage_pct=actual["coverage_pct"], direction_scored=actual["scored"],
             ann_vol_pct=float(100 * r.std() * np.sqrt(PERIODS_PER_YEAR)) if len(r) >= 30 else None,
             mean_gross_pct=float(100 * window(target.abs().sum(axis=1), w).mean()),
             worst_session_pct=float(100 * r.min()))
    return s


def dominance(candidate, reference):
    report = {}
    for w in ("development", "reused"):
        gains, losses, ties, missing = [], [], [], []
        for field in DOMINANCE_METRICS:
            a, b = candidate[w]["standard"][field], reference[w]["standard"][field]
            if a is None or b is None:
                missing.append(field)
            elif round(a, 6) > round(b, 6):
                gains.append(field)
            elif round(a, 6) < round(b, 6):
                losses.append(field)
            else:
                ties.append(field)
        report[w] = {"gains": gains, "losses": losses, "ties": ties, "missing": missing,
                     "dominates": bool(gains and not losses and not missing)}
    report["both"] = all(report[w]["dominates"] for w in ("development", "reused"))
    return report


def main(input_root, out):
    commit = subprocess.check_output(["git", "-C", input_root, "rev-parse", "HEAD"], text=True).strip()
    if commit != INPUT_VERSION or subprocess.run(
            ["git", "-C", input_root, "diff", "--quiet", "HEAD", "--", "data"], check=False).returncode != 0:
        raise ValueError("Expected the committed frozen dataset at f6a5efe")
    data = {k: read_market(input_root, k, AS_OF) for k in MARKETS}
    index = pd.DatetimeIndex(sorted(set().union(*(d.index for d in data.values()))))
    cutoff = index[index < "2022-07-01"]
    dev_data = {k: d.loc[d.index < "2022-07-01"] for k, d in data.items()}
    dev_frames, _ = portfolios(dev_data, cutoff)
    benchmark = equity_benchmark(data, index)
    dev_returns = pd.DataFrame({k: window(run(dev_data, dev_frames[k]).returns, "development")
                                for k in CANDIDATES})
    selected, table = selection(dev_returns, benchmark)
    manifest = {"selected": selected, "selection": table, "input_commit": commit,
                "protocol_sha256": hashlib.sha256((ROOT / "research/ROBUSTNESS_PROTOCOL.md").read_bytes()).hexdigest(),
                "as_of": str(index[-1].date())}
    write_json(out / "robustness-selection.json", manifest)
    print("Development selection locked:", selected, flush=True)

    frames, regimes = portfolios(data, index)
    for name, target in frames.items():
        pd.testing.assert_frame_equal(dev_frames[name], target.loc[cutoff], atol=1e-10, rtol=1e-10)
    runs = {name: run(data, target) for name, target in frames.items()}
    returns = pd.DataFrame({name: sim.returns for name, sim in runs.items()})
    frames["walk_forward"], folds = walk_forward_targets(frames, returns, benchmark)
    runs["walk_forward"] = run(data, frames["walk_forward"])
    stress = {name: run(data, target, stress=True) for name, target in frames.items()}

    report = {
        "manifest": manifest, "windows": {k: list(v) for k, v in WINDOWS.items()},
        "policies": {**REFERENCES, **CANDIDATES, "walk_forward": "Annual walk-forward selector"},
        "folds": folds,
        "pbo": pbo(dev_returns)["probability"],
        "metrics": {}, "coin_flip": {}, "dominance": {},
        "market_contributions_pct": {}, "regimes": {}, "paired_intervals": {}
    }
    for name, sim in runs.items():
        report["metrics"][name] = {
            w: {"standard": metrics(data, sim, frames[name], benchmark, w),
                "stress": metrics(data, stress[name], frames[name], benchmark, w)}
            for w in WINDOWS
        }
        sr = report["metrics"][name]["reused"]["standard"]
        print(name, sr["cagr_pct"], sr["sharpe"], sr["max_dd_pct"], flush=True)
        market = window(sim.contributions, "reused")
        np.testing.assert_allclose(market.sum(axis=1), window(sim.returns, "reused"), atol=1e-12)
        report["market_contributions_pct"][name] = (market.sum() * 100).to_dict()
        sliced = window(sim.returns, "reused")
        report["regimes"][name] = {
            str(regime): {"days": int(len(r)), "mean_session_pct": float(r.mean() * 100)}
            for regime, r in sliced.groupby(regimes.reindex(sliced.index))
        }

    jobs = [(name, data, frames[name], sim.returns, 2910 + i) for i, (name, sim) in enumerate(runs.items())]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for name, result in pool.map(coin_flip, jobs):
            report["coin_flip"][name] = result
            for w, stats in result.items():
                report["metrics"][name][w]["standard"]["coin_flip_score"] = 1. - stats["rank_p"]
            print("Randomized control complete:", name, flush=True)
    for name in (*CANDIDATES, "walk_forward"):
        report["dominance"][name] = {
            ref: dominance(report["metrics"][name], report["metrics"][ref])
            for ref in ("investor", "investor_half_kelly")
        }
        report["paired_intervals"][name] = {
            ref: block_uncertainty(window(runs[name].returns, "reused"), window(runs[ref].returns, "reused"))
            for ref in ("investor", "investor_half_kelly")
        }
    write_json(out / "robustness-study.json", report)
    rows = [{"policy": name, "window": w, "condition": condition, **stats}
            for name, periods in report["metrics"].items()
            for w, cases in periods.items() for condition, stats in cases.items()]
    pd.DataFrame(rows).to_csv(out / "robustness-scorecard.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Worktree at the frozen input commit f6a5efe")
    parser.add_argument("--out", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    main(args.input.resolve(), args.out.resolve())
