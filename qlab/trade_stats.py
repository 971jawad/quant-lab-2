"""Trade activity from simulated inventory, not from successive signal labels.

A cycle starts when a market's inventory leaves zero and ends when it returns
to zero or reverses. Scale-ins and partial exits belong to the same cycle.
P&L is in the simulator's initial-equity units, includes every allocated fee,
and is reported as closed-cycle P&L only after the whole cycle closes.

The input has session dates, not execution timestamps. Holding calendar days
must not be presented as exact holding hours, and daily bars cannot establish
single-pip fills or the intraday order of TP, SL, and trailing-stop events.
"""
import numpy as np
import pandas as pd

_REQUIRED = ("date", "market", "price", "units_per_initial_equity", "cost")
_TOLERANCE = 1e-12


def _session_date(value):
    date = pd.Timestamp(value)
    if pd.isna(date):
        raise ValueError("Fill and return dates must not be missing")
    if date.tzinfo is not None:
        date = date.tz_convert("America/New_York").tz_localize(None)
    return date.normalize()


def _prepare_fills(fills, end=None):
    """Filter dates before validating prices, so later fills cannot affect a window."""
    if fills.empty:
        return pd.DataFrame(columns=_REQUIRED)
    missing = set(_REQUIRED) - set(fills.columns)
    if missing:
        raise ValueError(f"Missing fill columns: {', '.join(sorted(missing))}")
    frame = fills.loc[:, list(_REQUIRED)].copy()
    frame["date"] = frame.date.map(_session_date)
    if end is not None:
        frame = frame.loc[frame.date < end]
    if frame.empty:
        return frame
    if frame.market.isna().any() or frame.market.astype(str).str.strip().eq("").any():
        raise ValueError("Every fill needs a market")
    frame["market"] = frame.market.astype(str)
    for column in ("price", "units_per_initial_equity", "cost"):
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    if not np.isfinite(frame[["price", "units_per_initial_equity", "cost"]].to_numpy(dtype=float)).all():
        raise ValueError("Fill prices, units and costs must be finite")
    if (frame.price <= 0).any() or (frame.cost < 0).any():
        raise ValueError("Fill prices must be positive and costs nonnegative")
    if ((frame.units_per_initial_equity == 0) & (frame.cost != 0)).any():
        raise ValueError("A zero-unit fill cannot carry an unattributable fee")
    # A stable sort preserves caller-provided execution order within a session.
    return frame.loc[frame.units_per_initial_equity != 0].sort_values("date", kind="stable")


def _inventory_cycles(frame):
    closed, opened = [], []
    for market, market_fills in frame.groupby("market", sort=True):
        units, gross_cash, fees = 0., 0., 0.
        entry, side = None, None
        for fill in market_fills.itertuples(index=False):
            delta = float(fill.units_per_initial_equity)
            price, fee, date = float(fill.price), float(fill.cost), fill.date
            reverses = units * delta < 0 and abs(delta) > abs(units) + _TOLERANCE
            if reverses:
                closing_units = -units
                closing_fee = fee * abs(closing_units / delta)
                parts = ((closing_units, closing_fee),
                         (delta - closing_units, fee - closing_fee))
            else:
                parts = ((delta, fee),)
            for change, part_fee in parts:
                if entry is None:
                    entry = date
                    side = "LONG" if change > 0 else "SHORT"
                    gross_cash, fees = 0., 0.
                gross_cash -= change * price
                fees += part_fee
                units += change
                if abs(units) <= _TOLERANCE:
                    closed.append({"market": market, "entry_date": str(entry.date()),
                                   "exit_date": str(date.date()), "side": side,
                                   "gross_pnl": float(gross_cash), "cost": float(fees),
                                   "net_pnl": float(gross_cash - fees),
                                   "calendar_days": int((date - entry).days)})
                    units, gross_cash, fees, entry, side = 0., 0., 0., None, None
        if entry is not None:
            # Cash flows of an open inventory are not its marked-to-market P&L.
            opened.append({"market": market, "entry_date": str(entry.date()),
                           "side": side, "units": float(units),
                           "gross_cash_flow": float(gross_cash),
                           "fees_paid": float(fees)})
    closed.sort(key=lambda cycle: (cycle["exit_date"], cycle["market"]))
    return closed, opened


def inventory_cycles(fills):
    """Return ``(closed_cycles, open_inventory)`` from the complete fill ledger.

    Callers must pass the history from flat inventory. A fill fragment beginning
    with an exit cannot identify the missing opening inventory or its cost basis.
    ``summarize_activity`` keeps pre-window fills to handle carried positions.
    """
    return _inventory_cycles(_prepare_fills(fills))


def summarize_activity(fills, returns, start=None, end=None):
    """Summarize activity over observed returns inside ``[start, end)``.

    Only cycles both entered and exited inside the window enter closed-trade PF.
    Cycles entered earlier but closed in the window are counted separately.
    Open inventory is reconstructed as of the last observed session in the
    window, never from fills after it. All fills, including resizes, are counted
    separately from completed directional cycles.

    Rates use elapsed calendar years of observed coverage (including the last
    session's date), not a requested future end date. PF is ``None`` when there
    is no loss denominator; an infinite or fabricated value is never serialized.
    """
    r = pd.Series(returns, copy=True)
    if len(r):
        r.index = pd.DatetimeIndex([_session_date(date) for date in r.index])
        if r.index.has_duplicates or not r.index.is_monotonic_increasing:
            raise ValueError("Return session dates must be unique and increasing")
        if not np.isfinite(r.to_numpy(dtype=float)).all():
            raise ValueError("Returns must be finite")
    lo = _session_date(start) if start is not None else (r.index[0] if len(r) else None)
    hi = _session_date(end) if end is not None else (r.index[-1] + pd.Timedelta(days=1) if len(r) else None)
    if lo is not None and hi is not None and hi <= lo:
        raise ValueError("The end of the activity window must follow its start")
    segment = r.loc[(r.index >= lo) & (r.index < hi)] if len(r) else r

    closed, opened, selected = [], [], pd.DataFrame(columns=_REQUIRED)
    complete, spanning = [], []
    years = None
    if len(segment):
        observed_start = segment.index[0]
        observed_end = segment.index[-1] + pd.Timedelta(days=1)
        # Preserve all earlier fills to reconstruct the true carried inventory.
        ledger = _prepare_fills(fills, end=observed_end)
        closed, opened = _inventory_cycles(ledger)
        complete = [cycle for cycle in closed
                    if pd.Timestamp(cycle["entry_date"]) >= observed_start]
        spanning = [cycle for cycle in closed
                    if pd.Timestamp(cycle["entry_date"]) < observed_start <= pd.Timestamp(cycle["exit_date"])]
        selected = ledger.loc[ledger.date >= observed_start]
        years = (observed_end - observed_start).days / 365.25
        for position in opened:
            position["carried_into_window"] = pd.Timestamp(position["entry_date"]) < observed_start
            position["as_of"] = str(segment.index[-1].date())
            position["calendar_days_held"] = int((segment.index[-1] - pd.Timestamp(position["entry_date"])).days)

    pnl = np.array([cycle["net_pnl"] for cycle in complete], dtype=float)
    gains, losses = float(pnl[pnl > 0].sum()), float(-pnl[pnl < 0].sum())
    day_gains = float(segment.loc[segment > 0].sum())
    day_losses = float(-segment.loc[segment < 0].sum())
    hold = np.array([cycle["calendar_days"] for cycle in complete], dtype=float)
    return {
        "closed_cycle_profit_factor": round(gains / losses, 3) if losses > 0 else None,
        "daily_profit_factor": round(day_gains / day_losses, 3) if day_losses > 0 else None,
        "closed_cycles": len(complete), "open_cycles": len(opened),
        "cross_window_cycles_excluded": len(spanning),
        "median_hold_calendar_days": round(float(np.median(hold)), 1) if len(hold) else None,
        "mean_hold_calendar_days": round(float(hold.mean()), 1) if len(hold) else None,
        "fills_including_resizes": len(selected),
        "fill_days": int(selected.date.nunique()) if len(selected) else 0,
        "fills_per_year": round(len(selected) / years, 1) if years else None,
        "cycles_per_year": round(len(complete) / years, 1) if years else None,
        "recent_closed_cycles": sorted(complete, key=lambda cycle: (cycle["exit_date"], cycle["market"]), reverse=True)[:10],
        "open_inventory": opened,
        "observed_start": str(segment.index[0].date()) if len(segment) else None,
        "observed_end_inclusive": str(segment.index[-1].date()) if len(segment) else None,
        "holding_time_precision": "ET session dates only; exact execution hours are unavailable",
    }
