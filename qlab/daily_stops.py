"""Conservative daily-OHLC stop diagnostics, never a promise of pip accuracy.

Signals are close decisions; entries and signal exits use a later available
bar's open. Stops use the worse opening price when gapped. Targets are filled
at their limit only after a strict crossing. A bar touching both barriers is
counted as ambiguous and resolves stop-first. Trailing levels update at the
close for the NEXT bar, never from an unknowable intrabar high/low ordering.

Position units are fixed between entry and exit. Equity is marked to every
daily close, including still-open positions. Values use initial equity 1.0;
they are not broker contract quantities and exclude financing/borrow costs.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .production import date_index, validate_bars


@dataclass
class StopSimulation:
    returns: pd.Series
    equity: pd.Series
    fills: pd.DataFrame
    closed_trades: pd.DataFrame
    open_position: dict | None
    ambiguous_count: int


FILL_COLUMNS = ["date", "market", "price", "units_per_initial_equity", "cost",
                "units_after", "event", "reason", "phase", "kind"]
TRADE_COLUMNS = ["market", "entry_date", "exit_date", "side", "entry_price",
                 "exit_price", "units", "entry_cost", "exit_cost", "net_pnl",
                 "planned_risk", "net_R", "calendar_days", "holding_bars",
                 "exit_reason", "ambiguous_bar"]


def simulate_daily_stops(data, signal, cost_per_side, risk_fraction=.005,
                         atr_multiple=2., trail_multiple=3.,
                         take_profit_multiple=None, execution_lag=1,
                         leverage_cap=1., atr_period=14, market="asset"):
    """Simulate one fixed-parameter, fixed-unit position at a time.

    ``take_profit_multiple=3`` means a 3R target: three times the initial
    stop distance, NOT three ATRs. ``None`` rides until signal reversal/flat or
    a stop. ``trail_multiple=None`` disables trailing. Entry risk includes the
    assumed entry and exit fees; gaps can still lose more than planned risk.
    ATR uses a simple trailing mean of true range. Both signal and entry ATR
    are lagged by ``execution_lag`` observations; trailing uses current-close
    information only after today's possible exits have been processed.

    A stop/target exit prohibits same-day reentry. An ordinary signal reversal
    can close and open at that day's open, paying both sides' costs. An older
    protective order triggered by an opening gap takes priority over reversal.
    """
    d = validate_bars(data)
    if not isinstance(execution_lag, int) or execution_lag < 1:
        raise ValueError("execution_lag must be a positive integer")
    if not isinstance(atr_period, int) or atr_period < 1:
        raise ValueError("atr_period must be a positive integer")
    values = {"cost_per_side": cost_per_side, "risk_fraction": risk_fraction,
              "atr_multiple": atr_multiple, "leverage_cap": leverage_cap}
    for name, value in values.items():
        if not np.isfinite(value) or (value < 0 if name == "cost_per_side" else value <= 0):
            raise ValueError(f"Invalid {name}")
    if risk_fraction > 1:
        raise ValueError("risk_fraction cannot exceed initial-equity fraction 1")
    for name, value in (("trail_multiple", trail_multiple), ("take_profit_multiple", take_profit_multiple)):
        if value is not None and (not np.isfinite(value) or value <= 0):
            raise ValueError(f"Invalid {name}")
    decisions = pd.Series(signal, copy=True)
    decisions.index = date_index(decisions.index)
    if decisions.index.has_duplicates:
        raise ValueError("Signal dates must be unique")
    decisions = decisions.reindex(d.index).fillna(0.).astype(float)
    if not decisions.isin([-1., 0., 1.]).all():
        raise ValueError("Signals must be -1, 0 or 1")
    desired = decisions.shift(execution_lag).fillna(0.)
    previous_close = d.close.shift(1)
    true_range = pd.concat([d.high - d.low, (d.high - previous_close).abs(),
                            (d.low - previous_close).abs()], axis=1).max(axis=1)
    atr = true_range.rolling(atr_period, min_periods=atr_period).mean()
    entry_atr = atr.shift(execution_lag)

    cash, units, prior_equity = 1., 0., 1.
    active = None
    fills, trades, equities, returns = [], [], [], []
    ambiguous_count = 0

    def fill(date, price, change, event, reason, phase):
        nonlocal cash, units
        fee = abs(change) * cost_per_side
        cash -= change * price + fee
        units += change
        if abs(units) < 1e-14:
            units = 0.
        fills.append({"date": str(date.date()), "market": market, "price": float(price),
                      "units_per_initial_equity": float(change), "cost": float(fee),
                      "units_after": float(units), "event": event, "reason": reason,
                      "phase": phase, "kind": "SIMULATED_DAILY_OHLC"})
        return fee

    def close_position(i, date, price, reason, phase, ambiguous=False):
        nonlocal active
        old_units = units
        exit_cost = fill(date, price, -old_units, "EXIT", reason, phase)
        net = old_units * (price - active["entry_price"]) - active["entry_cost"] - exit_cost
        trades.append({"market": market, "entry_date": str(active["entry_date"].date()),
                       "exit_date": str(date.date()), "side": "LONG" if old_units > 0 else "SHORT",
                       "entry_price": active["entry_price"], "exit_price": float(price),
                       "units": float(abs(old_units)), "entry_cost": active["entry_cost"],
                       "exit_cost": float(exit_cost), "net_pnl": float(net),
                       "planned_risk": active["planned_risk"],
                       "net_R": float(net / active["planned_risk"]),
                       "calendar_days": int((date - active["entry_date"]).days),
                       "holding_bars": int(i - active["entry_i"] + 1),
                       "exit_reason": reason, "ambiguous_bar": bool(ambiguous)})
        active = None

    for i, (date, bar) in enumerate(d.iterrows()):
        wanted = float(desired.iloc[i])
        barrier_exit = False
        if active is not None:
            direction = np.sign(units)
            if (bar.open - active["stop"]) * direction <= 0:
                close_position(i, date, float(bar.open), "stop_gap", "open")
                barrier_exit = True
            elif active["target"] is not None and (bar.open - active["target"]) * direction > 0:
                close_position(i, date, active["target"], "target_gap_conservative", "open")
                barrier_exit = True
            elif wanted != direction:
                close_position(i, date, float(bar.open), "signal_reversal" if wanted else "signal_flat", "open")

        if active is None and wanted and not barrier_exit:
            known_atr = entry_atr.iloc[i]
            if np.isfinite(known_atr) and known_atr > 0:
                distance = float(atr_multiple * known_atr)
                stop = float(bar.open - wanted * distance)
                if stop > 0:
                    quantity = min(prior_equity * risk_fraction / (distance + 2 * cost_per_side),
                                   prior_equity * leverage_cap / bar.open)
                    if quantity > 0:
                        cost = fill(date, float(bar.open), wanted * quantity, "ENTRY", "signal", "open")
                        active = {"entry_date": date, "entry_i": i, "entry_price": float(bar.open),
                                  "entry_cost": float(cost), "stop": stop,
                                  "initial_stop": stop, "initial_atr": float(known_atr),
                                  "target": float(bar.open + wanted * distance * take_profit_multiple)
                                            if take_profit_multiple is not None else None,
                                  "planned_risk": float(quantity * (distance + 2 * cost_per_side))}

        if active is not None:
            direction = np.sign(units)
            stop_hit = bar.low <= active["stop"] if direction > 0 else bar.high >= active["stop"]
            target_hit = (bar.high > active["target"] if direction > 0 else bar.low < active["target"]) if active["target"] is not None else False
            ambiguous = bool(stop_hit and target_hit)
            ambiguous_count += int(ambiguous)
            if stop_hit:
                price = min(float(bar.open), active["stop"]) if direction > 0 else max(float(bar.open), active["stop"])
                close_position(i, date, price, "stop", "intrabar", ambiguous)
            elif target_hit:
                close_position(i, date, active["target"], "target", "intrabar")

        # Current-close information may update an order only for a later bar.
        if active is not None and trail_multiple is not None and np.isfinite(atr.iloc[i]):
            proposed = float(bar.close - np.sign(units) * trail_multiple * atr.iloc[i])
            active["stop"] = max(active["stop"], proposed) if units > 0 else min(active["stop"], proposed)
        equity = float(cash + units * bar.close)
        if equity <= 0 or not np.isfinite(equity):
            raise ValueError(f"Simulation insolvent at {date.date()}")
        returns.append(equity / prior_equity - 1)
        equities.append(equity)
        prior_equity = equity

    open_position = None
    if active is not None:
        unrealized = units * (d.close.iloc[-1] - active["entry_price"]) - active["entry_cost"]
        open_position = {"market": market, "entry_date": str(active["entry_date"].date()),
                         "side": "LONG" if units > 0 else "SHORT", "units": float(units),
                         "entry_price": active["entry_price"], "last_price": float(d.close.iloc[-1]),
                         "initial_stop": active["initial_stop"], "stop_next_bar": active["stop"],
                         "target": active["target"], "initial_atr": active["initial_atr"],
                         "unrealized_net_pnl": float(unrealized),
                         "liquidation_estimate_net_pnl": float(unrealized - abs(units) * cost_per_side),
                         "calendar_days": int((d.index[-1] - active["entry_date"]).days)}
    return StopSimulation(pd.Series(returns, index=d.index, name="ret"),
                          pd.Series(equities, index=d.index, name="equity"),
                          pd.DataFrame(fills, columns=FILL_COLUMNS),
                          pd.DataFrame(trades, columns=TRADE_COLUMNS),
                          open_position, ambiguous_count)
