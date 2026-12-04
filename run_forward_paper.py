"""Record and settle independent prospective candidate paper accounts."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from qlab.improvements import apply_caps
from qlab.team_models import scaled_targets, signals
from run_forward_challengers import INCUMBENT, NAMES, PROTOCOL, SELECTOR, load_data, simulate_policies, target_frames
from run_paper import initial_state, quote_prices, session_day, settle, summarize
from run_quant_lab2 import ROOT, write_json
from run_robustness_study import portfolios
from run_team_ml import START

VERSION = "forward-challengers-v1"
LINEUP = ROOT / "research/FORWARD_PAPER_LINEUP.md"
ADDED = {
    "investor": "Investor guard",
    "fixed_125": "Investor fixed 1.25×",
    "long_only_75_25": "Long-only 75/25 trader/investor blend",
    "blend_brake": "75/25 blend with volatility brake",
    "blend_half_kelly": "Signed trader/investor blend with half Kelly",
    "mix": "50/50 half Kelly and braked 75/25 blend",
    "equity_cap_35": "Investor fixed 1.25× with 35% equity cap",
    "team_agreement": "Trader, investor and ML agreement",
}
PAPER_NAMES = {**NAMES, **ADDED}


def lineup_frames(data, frames):
    index = frames[INCUMBENT].index
    earlier, _ = portfolios(data, index)
    agreement = signals(data, index)["team_agreement"]
    agreement = scaled_targets(data, agreement.mul(pd.Series(index >= START, index=index), axis=0))
    additions = {
        **{name: earlier[name] for name in ADDED if name in earlier},
        "equity_cap_35": earlier["equity_cap"],
        "mix": apply_caps((frames["half_kelly"] + earlier["blend_brake"]) / 2, capped=True),
        "team_agreement": agreement,
    }
    return {**frames, **{name: additions[name] for name in ADDED}}


def load_state(path, protocol_hash, lineup_hash):
    if not path.exists():
        state = {"protocol_sha256": protocol_hash, "accounts": {}}
    else:
        state = json.loads(path.read_text())
        expected = PAPER_NAMES if "lineup_sha256" in state else NAMES
        if (state["protocol_sha256"] != protocol_hash or set(state["accounts"]) != set(expected)
                or state.get("lineup_sha256", lineup_hash) != lineup_hash):
            raise ValueError("Archived paper orders require the original frozen protocols and policy list")
    state["lineup_sha256"] = lineup_hash
    for name in PAPER_NAMES:
        state["accounts"].setdefault(name, {**initial_state(), "policy": f"{VERSION}-{name}"})
    return state


def capture_orders(accounts, frames, data, chosen, now):
    day = session_day(now)
    decision = frames[INCUMBENT].index[-1]
    if decision >= day:
        raise ValueError("Forward paper orders require completed model bars")
    ages = {market: (day - bars.index[-1]).days for market, bars in data.items()}
    available = [market for market, age in ages.items() if 0 <= age <= 4]
    data_hash = hashlib.sha256(pd.util.hash_pandas_object(
        pd.concat(data, names=["market", "date"]), index=True).to_numpy().tobytes()).hexdigest()
    for name, state in accounts.items():
        if state["orders"] and session_day(state["orders"][-1]["recorded_utc"]) >= day:
            continue
        state["orders"].append({
            "recorded_utc": now.isoformat(), "model_data_as_of": str(decision.date()),
            "eligible_date": str((day + pd.Timedelta(days=2)).date()), "price_input_sha256": data_hash,
            "targets": frames[name].iloc[-1].reindex(available).to_dict(),
            "missing_or_stale_targets": sorted(set(data) - set(available)),
            "candidate_policy": chosen if name == SELECTOR else name, "halted": False,
        })


def main(root):
    now = pd.Timestamp.now(tz="UTC")
    path = root / "research/forward_paper.json"
    protocol_hash = hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()
    lineup_hash = hashlib.sha256(LINEUP.read_bytes()).hexdigest()
    state = load_state(path, protocol_hash, lineup_hash)
    data = load_data(root, now)
    frames, _, folds = simulate_policies(data, target_frames(data))
    capture_orders(state["accounts"], lineup_frames(data, frames), data, folds[-1]["selected"], now)

    quotes = {market: bars for market, bars in quote_prices().items() if market in data}
    reports = {}
    for name, account in state["accounts"].items():
        settle(account, quotes, now, rebalance_band=.03, circuit_breaker=True)
        report = summarize(account, {})
        reports[name] = {key: report[key] for key in
                         ("latest_order", "recent_orders", "metrics", "days", "open_inventory", "closed_cycles")}
        reports[name]["first_order_utc"] = account["orders"][0]["recorded_utc"] if account["orders"] else None
        reports[name]["cooloff_sessions_left"] = account.get("cooloff", 0)
        print(f"{name}: {len(account['orders'])} recorded orders, {len(account['days'])} settled dates")
    write_json(path, state)
    write_json(root / "docs/forward-paper.json", {
        "generated_utc": now.isoformat(), "protocol_sha256": protocol_hash, "policies": reports,
        "lineup_sha256": lineup_hash, "names": PAPER_NAMES, "raw_quote_markets": sorted(quotes),
    })
    write_json(root / "docs/forward-orders.json", {
        "generated_utc": now.isoformat(), "names": PAPER_NAMES,
        "policies": {name: report["recent_orders"] for name, report in reports.items()},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    main(parser.parse_args().root)
