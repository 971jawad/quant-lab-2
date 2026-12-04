"""Test two fixed hybrids against the reference sizing policies."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from qlab.evidence import block_uncertainty
from qlab.improvements import UNIVERSE, _asof_target, apply_caps
from qlab.metrics import deflated_sharpe
from qlab.production import LONG_ONLY, MARKETS
from qlab.scorecard import equity_benchmark
from qlab.team_models import TRADER, rule_signals, scaled_targets
from run_blend_study import run
from run_kelly_study import WINDOWS, kelly_multipliers, window
from run_quant_lab2 import ROOT, read_market, write_json
from run_robustness_study import INPUT_VERSION, coin_flip, metrics, volatility_brake
from run_team_ml import AS_OF

NAMES = {
    "investor": "Investor guard",
    "half_kelly": "Investor half Kelly",
    "blend_brake": "75/25 blend with volatility brake",
    "mix": "50/50 exposure hybrid",
    "kelly_brake": "Half Kelly with volatility brake",
}
HYBRIDS = ("mix", "kelly_brake")
REFERENCES = ("half_kelly", "blend_brake")
CUTS = ("2021-01-01", "2022-07-01", "2024-08-05")
START_CASH = 100_000


def targets(data, index, excluded=()):
    rules = {market: rule_signals(data[market], market) for market in UNIVERSE}
    signals = {}
    for name in ("diversified_guard", *TRADER):
        signals[name] = pd.DataFrame({
            market: _asof_target(rules[market][name], index) if market not in excluded else 0.
            for market in UNIVERSE
        }, index=index)
    guard = signals["diversified_guard"]
    trader = sum(signals[name] for name in TRADER) / len(TRADER)
    blend = .75 * guard + .25 * trader.clip(lower=0.)
    active = pd.Series(index >= pd.Timestamp("2017-01-01"), index=index)
    investor = scaled_targets(data, guard.mul(active, axis=0))
    blend = scaled_targets(data, blend.mul(active, axis=0))
    investor_returns = run(data, investor).returns
    blend_returns = run(data, blend).returns

    half_kelly = apply_caps(investor.mul(kelly_multipliers(investor_returns)["half_kelly"], axis=0), capped=True)
    blend_brake = apply_caps(blend.mul(1.25 * volatility_brake(blend_returns), axis=0), capped=True)
    return {
        "investor": investor,
        "half_kelly": half_kelly,
        "blend_brake": blend_brake,
        "mix": apply_caps((half_kelly + blend_brake) / 2, capped=True),
        "kelly_brake": apply_caps(half_kelly.mul(volatility_brake(investor_returns), axis=0), capped=True),
    }


def compound(returns):
    if returns.empty:
        raise ValueError("Cannot compound an empty window")
    equity = (1 + returns).cumprod()
    initial_day = returns.index[0]
    final_day = returns.index[-1]
    years = ((final_day - initial_day).days + 1) / 365.2425
    return {
        "calendar_cagr_pct": float((equity.iloc[-1] ** (1 / years) - 1) * 100) if len(returns) >= 30 else None,
        "ending_equity": float(equity.iloc[-1] * START_CASH),
        "calendar_days": (final_day - initial_day).days + 1,
        "decline_pct": float((equity / equity.cummax().clip(lower=1) - 1).min() * 100),
    }


def score_policy(data, sim, target, benchmark, w):
    r = window(sim.returns, w)
    values = metrics(data, sim, target, benchmark, w)
    compounded = compound(r)
    np.testing.assert_allclose(values["max_dd_pct"], compounded["decline_pct"], atol=1e-6, rtol=0)
    values.update({key: value for key, value in compounded.items() if key != "decline_pct"})
    values.update(dsr_trials=2, dsr_approx=deflated_sharpe(r, 2) if len(r) >= 60 else None)
    return values


def validate_exposures(frames, excluded=()):
    equities = [market for market in UNIVERSE if market in LONG_ONLY]
    for target in frames.values():
        assert (target.abs() <= .35 + 1e-12).all().all()
        assert target[equities].abs().sum(axis=1).le(.60 + 1e-12).all()
        assert target.abs().sum(axis=1).le(1.20 + 1e-12).all()
        for market in excluded:
            assert target[market].eq(0.).all()


def audit_prefixes(data, index, frames, simulations):
    for cut in CUTS:
        prefix_index = index[index < cut]
        prefix_data = {k: bars.loc[bars.index < cut] for k, bars in data.items()}
        truncated = targets(prefix_data, prefix_index)
        for name in NAMES:
            pd.testing.assert_frame_equal(truncated[name], frames[name].loc[prefix_index], atol=1e-11, rtol=1e-11)
            prefix = run(prefix_data, truncated[name])
            pd.testing.assert_series_equal(prefix.returns, simulations[name].returns.loc[prefix_index])
            pd.testing.assert_frame_equal(prefix.contributions, simulations[name].contributions.loc[prefix_index])
        print(f"Prefix audit passed through {prefix_index[-1].date()}", flush=True)


def market_dependence(data, index, benchmark):
    results = {}
    for excluded in [()] + [(k,) for k in UNIVERSE] + [("ES", "MNQ")]:
        frames = targets(data, index, excluded)
        validate_exposures(frames, excluded)
        row = {}
        for name, target in frames.items():
            sim = run(data, target)
            score = score_policy(data, sim, target, benchmark, "reused")
            row[name] = {k: score[k] for k in ("calendar_cagr_pct", "ending_equity", "max_dd_pct",
                                              "sharpe", "sortino", "calmar")}
        results[" + ".join(excluded) if excluded else "None"] = row
        print("Universe check complete:", excluded or "full", flush=True)
    return results


def verify_previous_reference(scores):
    prior = json.loads((ROOT / "docs/robustness-study.json").read_text())["metrics"]
    for name, old in (("investor", "investor"), ("half_kelly", "investor_half_kelly"),
                      ("blend_brake", "blend_brake")):
        for w in WINDOWS:
            for mode in ("standard", "stress"):
                for metric in ("total_return_pct", "max_dd_pct", "cagr_pct", "sharpe"):
                    assert scores[name][w][mode][metric] == prior[old][w][mode][metric], (name, w, mode, metric)


def objective(scores, name):
    result = {}
    for w in WINDOWS:
        result[w] = {}
        for mode in ("standard", "stress"):
            m = scores[name][w][mode]
            cagr_diff = (m["calendar_cagr_pct"] - scores["half_kelly"][w][mode]["calendar_cagr_pct"]
                         if m["calendar_cagr_pct"] is not None else None)
            dd_diff = m["max_dd_pct"] - scores["blend_brake"][w][mode]["max_dd_pct"]
            result[w][mode] = {"cagr_diff_pp_vs_half_kelly": cagr_diff,
                               "drawdown_improvement_pp_vs_blend_brake": dd_diff,
                               "meets_both": None if cagr_diff is None else bool(cagr_diff >= 0 and dd_diff >= 0)}
    return result


def main(input_root, out):
    commit = subprocess.check_output(["git", "-C", input_root, "rev-parse", "HEAD"], text=True).strip()
    if commit != INPUT_VERSION or subprocess.run(
            ["git", "-C", input_root, "diff", "--quiet", "HEAD", "--", "data"], check=False).returncode != 0:
        raise ValueError("Expected committed data at f6a5efe")
    data = {market: read_market(input_root, market, AS_OF) for market in MARKETS}
    index = pd.DatetimeIndex(sorted(set().union(*(value.index for value in data.values()))))
    frames = targets(data, index)
    validate_exposures(frames)
    normal = {name: run(data, target) for name, target in frames.items()}
    audit_prefixes(data, index, frames, normal)
    stress = {name: run(data, target, stress=True) for name, target in frames.items()}
    benchmark = equity_benchmark(data, index)
    scores = {
        name: {
            w: {mode: score_policy(data, sims[name], target, benchmark, w)
                for mode, sims in (("standard", normal), ("stress", stress))}
            for w in WINDOWS
        } for name, target in frames.items()
    }
    verify_previous_reference(scores)
    print("Previous reference scores reproduced.", flush=True)

    tests = [(name, data, frames[name], normal[name].returns, 611 + i) for i, name in enumerate(NAMES)]
    with ProcessPoolExecutor(max_workers=2) as worker:
        controls = dict(worker.map(coin_flip, tests))
    intervals = {
        name: {
            ref: block_uncertainty(window(normal[name].returns, "reused"), window(normal[ref].returns, "reused"))
            for ref in REFERENCES
        } for name in HYBRIDS
    }
    paths = {
        w: [{"date": str(date.date()), **{name: amount for name, amount in row.items()}}
            for date, row in (1 + window(pd.DataFrame({k: s.returns for k, s in normal.items()}), w))
            .cumprod().mul(START_CASH).iterrows()]
        for w in WINDOWS
    }
    report = {
        "input_commit": commit, "as_of": str(index[-1].date()),
        "protocol_sha256": hashlib.sha256((ROOT / "research/HYBRID_COMPOUNDING_PROTOCOL.md").read_bytes()).hexdigest(),
        "names": NAMES, "windows": WINDOWS, "start_cash": START_CASH, "metrics": scores,
        "primary_hybrid": "mix", "compounding": paths, "coin_flip": controls,
        "target_vs_references": {name: objective(scores, name) for name in HYBRIDS},
        "paired_intervals": intervals, "excluded_markets": market_dependence(data, index, benchmark),
        "prefix_audit_cutoffs_exclusive": CUTS,
    }
    write_json(out / "hybrid-study.json", report)
    flat = [{"policy": name, "window": w, "condition": mode, **row,
             "coin_flip_p": controls[name][w]["rank_p"] if mode == "standard" else None}
            for name, periods in scores.items() for w, conditions in periods.items()
            for mode, row in conditions.items()]
    pd.DataFrame(flat).to_csv(out / "hybrid-scorecard.csv", index=False)
    pd.DataFrame([dict(excluded=excluded, policy=name, **metrics)
                  for excluded, values in report["excluded_markets"].items()
                  for name, metrics in values.items()]).to_csv(out / "hybrid-universe-sensitivity.csv", index=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", required=True, type=Path)
    cli.add_argument("--out", default=ROOT / "docs", type=Path)
    options = cli.parse_args()
    main(options.input.resolve(), options.out.resolve())
