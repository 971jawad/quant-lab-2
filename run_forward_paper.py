"""Record and settle independent prospective candidate paper accounts."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from run_forward_challengers import INCUMBENT, NAMES, PROTOCOL, SELECTOR, load_data, simulate_policies, target_frames
from run_paper import initial_state, quote_prices, session_day, settle, summarize
from run_quant_lab2 import ROOT, write_json

VERSION = "forward-challengers-v1"


def capture_orders(accounts, frames, data, chosen, now):
    day = session_day(now)
    decision = frames[INCUMBENT].index[-1]
    if decision >= day:
        raise ValueError("Forward paper orders require completed model bars")
    if decision >= day:
        raise ValueError("Paper orders require completed market dates only")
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
    state = json.loads(path.read_text()) if path.exists() else {
        "protocol_sha256": protocol_hash,
        "accounts": {name: {**initial_state(), "policy": f"{VERSION}-{name}"} for name in NAMES},
    }
    if state["protocol_sha256"] != protocol_hash or set(state["accounts"]) != set(NAMES):
        raise ValueError("Archived paper orders require the original frozen protocol and policy list")
    data = load_data(root, now)
    frames, _, folds = simulate_policies(data, target_frames(data))
    capture_orders(state["accounts"], frames, data, folds[-1]["selected"], now)

    quotes = {market: bars for market, bars in quote_prices().items() if market in data}
    reports = {}
    for name, account in state["accounts"].items():
        settle(account, quotes, now, rebalance_band=.03, circuit_breaker=True)
        report = summarize(account, {})
        reports[name] = {key: report[key] for key in
                         ("latest_order", "metrics", "days", "open_inventory", "closed_cycles")}
        reports[name]["cooloff_sessions_left"] = account.get("cooloff", 0)
        print(f"{name}: {len(account['orders'])} recorded orders, {len(account['days'])} settled dates")
    write_json(path, state)
    write_json(root / "docs/forward-paper.json", {
        "generated_utc": now.isoformat(), "protocol_sha256": protocol_hash, "policies": reports,
        "raw_quote_markets": sorted(quotes),
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    main(parser.parse_args().root)
