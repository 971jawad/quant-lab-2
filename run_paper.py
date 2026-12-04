"""Record forward paper orders and settle them against completed raw proxy bars."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
import pandas as pd

from qlab.production import COST, ET, PERIODS_PER_YEAR, completed_bars, validate_bars
from qlab.scorecard import score
from qlab.trade_stats import inventory_cycles
from run_live_update import YMAP, yahoo_et_daily
from run_quant_lab2 import ROOT, write_json

ACCOUNT_CASH = 100_000
POLICY = "ql2-baseline-forward-v1"
OIL = "WTI_REFERENCE"
PAPER_SYMBOLS = {k: v for k, v in YMAP.items() if k != "WTIUSD"}
PAPER_SYMBOLS[OIL] = YMAP["WTIUSD"]
REFERENCE_MARKETS = ("XAUUSD", "MNQ", "ES", "JPXJPY", OIL)


def session_day(utc):
    return pd.Timestamp(utc).tz_convert(ET).tz_localize(None).normalize()


def initial_state():
    return {"policy": POLICY, "initial_equity": ACCOUNT_CASH, "orders": [], "days": [],
            "inventory": {}, "last_settled": None}


def capture_order(state, report, now):
    day = session_day(now)
    if state["orders"] and session_day(state["orders"][-1]["recorded_utc"]) >= day:
        return
    targets = {}
    for row in report["positions"]:
        market = row["market"]
        age = (day - pd.Timestamp(row["as_of"])).days
        if market in PAPER_SYMBOLS and 0 <= age <= 4 and row["fresh"]:
            targets[market] = row["next_open_exposure"]
    state["orders"].append({"recorded_utc": now.isoformat(),
                            "eligible_date": str((day + pd.Timedelta(days=1)).date()),
                            "model_data_as_of": report["data_as_of"],
                            "model_sha256": report["input_and_engine_sha256"],
                            "targets": targets, "halted": report["risk"]["halted"]})


def quote_prices():
    def fetch(item):
        market, symbol = item
        try:
            frame = yahoo_et_daily(symbol, period="30d")
            if frame is not None and not frame.empty:
                return market, validate_bars(frame)
        except Exception as exc:
            print(f"{market}: {exc}")
        return market, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return {name: frame for name, frame in pool.map(fetch, PAPER_SYMBOLS.items()) if frame is not None}


def settle(state, quotes, now, *, rebalance_band=0., circuit_breaker=False):
    if not state["orders"]:
        return
    today = session_day(now)
    frames = {k: completed_bars(v, now) for k, v in quotes.items() if k != OIL}
    orders = state["orders"]
    first = pd.Timestamp(orders[0]["eligible_date"])
    prior_day = pd.Timestamp(state["last_settled"]) if state["last_settled"] else first - pd.Timedelta(days=1)
    # Leave a full additional day for late vendor bars. On the next run, gaps
    # are disclosed and frozen, while a total outage never fabricates a session.
    cutoff = today - pd.Timedelta(days=2)
    dates = sorted(set().union(*(v.index for v in frames.values())))
    equity = state["days"][-1]["equity"] if state["days"] else state["initial_equity"]
    peak = max(state["initial_equity"], *(d["equity"] for d in state["days"])) if state["days"] else equity
    inventory = state["inventory"]
    risk_peak = state.get("risk_peak", peak)
    cooloff = state.get("cooloff", 0)
    for date in dates:
        if not prior_day < date <= cutoff:
            continue
        eligible = [o for o in orders if pd.Timestamp(o["eligible_date"]) <= date]
        if not eligible:
            continue
        order = eligible[-1]
        valid_order = (date - pd.Timestamp(order["eligible_date"])).days <= 3
        before = equity
        if before <= 0:
            raise ValueError("Paper account equity must remain positive")
        session_rows, missing = [], []
        for market in sorted(set(PAPER_SYMBOLS) - {OIL}):
            if market not in frames or date not in frames[market].index:
                if market in inventory or market in order["targets"]:
                    missing.append(market)
                continue
            bar = frames[market].loc[date]
            price, close = float(bar.open), float(bar.close)
            old = inventory.get(market, {"units": 0., "last_close": price})
            units_before = old["units"]
            requested = order["targets"].get(market)
            desired = 0. if order["halted"] or cooloff or not valid_order or requested is None else float(requested)
            # A stale or halted symbol is flattened at its next observable bar.
            units = before * desired / price
            if units * units_before > 0 and abs(desired - units_before * price / before) < rebalance_band:
                units = units_before
            delta = units - units_before
            fees = abs(delta) * COST[market]
            gap = units_before * (price - old["last_close"])
            intraday = units * (close - price)
            pnl = gap + intraday - fees
            if abs(units) > 1e-12:
                inventory[market] = {"units": units, "last_close": close, "mark_date": str(date.date())}
            else:
                inventory.pop(market, None)
            if abs(units_before) < 1e-12 and abs(units) < 1e-12:
                continue
            direction = "LONG" if units > 0 else "SHORT" if units < 0 else "FLAT"
            action = ("HOLD" if abs(delta) < 1e-12 else "OPEN" if abs(units_before) < 1e-12
                      else "CLOSE" if abs(units) < 1e-12 else "REVERSE" if units * units_before < 0
                      else "RESIZE")
            correct = bool(intraday > 0) if units and price != close else None
            session_rows.append({"market": market, "symbol": PAPER_SYMBOLS[market],
                                 "direction": direction, "action": action, "open": price,
                                 "close": close, "units_change": delta, "units": units, "fees": fees,
                                 "overnight_pnl": gap, "session_pnl": intraday, "net_pnl": pnl,
                                 "direction_correct": correct})
        pnl = sum(x["net_pnl"] for x in session_rows)
        equity += pnl
        peak = max(peak, equity)
        if circuit_breaker:
            risk_peak = max(risk_peak, equity)
            if cooloff:
                cooloff -= 1
                if not cooloff:
                    risk_peak = equity
            elif equity / risk_peak - 1. <= -.12:
                cooloff = 60
            state.update(risk_peak=risk_peak, cooloff=cooloff)
        state["days"].append({"date": str(date.date()), "order_utc": order["recorded_utc"],
                              "start_equity": before, "equity": equity, "net_pnl": pnl,
                              "return": pnl / before, "drawdown": equity / peak - 1.,
                              "markets_missing": missing, "markets": session_rows})
        state["last_settled"] = str(date.date())


def reference_closes(quotes, previous=None):
    """Keep the last known dated close when a reference source is unavailable."""
    closes = {
        market: row for market, row in (previous or {}).items()
        if market in REFERENCE_MARKETS and row.get("symbol") == PAPER_SYMBOLS[market]
    }
    for market in REFERENCE_MARKETS:
        frame = quotes.get(market)
        if frame is None or frame.empty:
            continue
        date = str(frame.index[-1].date())
        if market not in closes or date >= closes[market]["as_of"]:
            closes[market] = {"symbol": PAPER_SYMBOLS[market], "close": float(frame.close.iloc[-1]),
                              "as_of": date}
    return closes


def summarize(state, quotes, previous_references=None):
    days = state["days"]
    fills = pd.DataFrame([
        {"date": d["date"], "market": m["market"], "price": m["open"],
         "units_per_initial_equity": m["units_change"], "cost": m["fees"]}
        for d in days for m in d["markets"] if m["action"] != "HOLD"
    ])
    cycles, opened = inventory_cycles(fills)
    for cycle in cycles:
        market, entry, exit_ = cycle["market"], cycle["entry_date"], cycle["exit_date"]
        for date, field in ((entry, "entry_price"), (exit_, "exit_price")):
            cycle[field] = next(m["open"] for d in days if d["date"] == date
                                for m in d["markets"] if m["market"] == market)
    observed = [(d, m) for d in days for m in d["markets"] if m["direction_correct"] is not None]
    correct = sum(m["direction_correct"] for _, m in observed)
    r = pd.Series([d["return"] for d in days], index=pd.to_datetime([d["date"] for d in days]))
    metrics = score(r, None, PERIODS_PER_YEAR, 1, fills)
    profitable = [d["net_pnl"] for d in days if d["net_pnl"] > 0]
    losing = [d["net_pnl"] for d in days if d["net_pnl"] < 0]
    running = streak = 0
    for d in days:
        running = running + 1 if d["net_pnl"] < 0 else 0
        streak = max(streak, running)
    realized = sum(t["net_pnl"] for t in cycles)
    equity = days[-1]["equity"] if days else state["initial_equity"]
    marked_open = 0.
    for position in opened:
        mark = state["inventory"][position["market"]]
        position.update(mark)
        position["net_marked_pnl"] = (position["gross_cash_flow"] +
                                      position["units"] * mark["last_close"] - position["fees_paid"])
        marked_open += position["net_marked_pnl"]
    change = equity - state["initial_equity"]
    if not np.isclose(realized + marked_open, change, atol=1e-7, rtol=0):
        raise ValueError("Paper trade cash flows do not reconcile to marked account equity")
    metrics.update({"net_pnl": change, "realized_closed_cycles_pnl": realized, "open_marked_pnl": marked_open,
                    "equity": equity, "direction_correct": correct, "direction_total": len(observed),
                    "direction_accuracy_pct": 100*correct/len(observed) if observed else None,
                    "win_day_pct": 100*len(profitable)/len(days) if days else None,
                    "average_profit_day": float(np.mean(profitable)) if profitable else None,
                    "average_loss_day": float(np.mean(losing)) if losing else None,
                    "worst_day": min((d["net_pnl"] for d in days), default=None),
                    "max_consecutive_losing_days": streak if days else None,
                    "average_daily_fills": len(fills)/len(days) if days else None,
                    "daily_sharpe": metrics["sharpe"]/np.sqrt(PERIODS_PER_YEAR) if metrics["sharpe"] is not None else None,
                    "daily_sortino": metrics["sortino"]/np.sqrt(PERIODS_PER_YEAR) if metrics["sortino"] is not None else None})
    by_market = {}
    for market in sorted(PAPER_SYMBOLS.keys() - {OIL}):
        rows = [m for _, m in observed if m["market"] == market]
        by_market[market] = {"correct": sum(m["direction_correct"] for m in rows), "total": len(rows)}
    references = reference_closes(quotes, previous_references)
    oil = {**references[OIL], "label": "WTI futures reference (quote only)"} if OIL in references else None
    return {"policy": state["policy"], "initial_equity": state["initial_equity"],
            "metrics": metrics, "direction_by_market": by_market,
            "latest_order": state["orders"][-1] if state["orders"] else None,
            "recent_orders": state["orders"][-8:],
            "days": days, "closed_cycles": cycles, "open_inventory": opened, "oil_reference": oil,
            "reference_closes": references,
            "execution": "Paper fills use raw Yahoo proxy opens after a saved signal’s ET date. Results settle after one extra day for late bars. Each day scores active positions from open to close. Flat moves are unscored. Costs are modeled. Index and continuous futures proxy prices differ from broker fills."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    root = args.root
    now = pd.Timestamp.now(tz="UTC")
    state_file = root / "research/paper_account.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else initial_state()
    if state["policy"] != POLICY:
        raise ValueError("Use a new account for a new policy")
    report = json.loads((root / "docs/data.json").read_text())
    if session_day(report["generated_utc"]) != session_day(now):
        raise ValueError("Build a current research report before recording orders")
    quotes = quote_prices()
    prior_report_path = root / "docs/paper.json"
    prior_report = json.loads(prior_report_path.read_text()) if prior_report_path.exists() else {}
    previous_references = prior_report.get("reference_closes", {})
    if OIL not in previous_references and prior_report.get("oil_reference"):
        previous_references[OIL] = prior_report["oil_reference"]
    capture_order(state, report, now)
    settle(state, quotes, now)
    result = summarize(state, quotes, previous_references)
    result["generated_utc"] = now.isoformat()
    write_json(state_file, state)
    write_json(root / "docs/paper.json", result)
    fields = ["date", "order_utc", "start_equity", "equity", "net_pnl", "return", "drawdown"]
    pd.DataFrame(state["days"]).reindex(columns=fields).to_csv(root / "docs/paper-daily.csv", index=False)
    print(f"Paper orders saved: {len(state['orders'])}. Settled days: {len(state['days'])}. Quote feeds: {sorted(quotes)}")


if __name__ == "__main__":
    main()
