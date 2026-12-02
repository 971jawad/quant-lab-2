import numpy as np
import pandas as pd
import pytest

from qlab.trade_stats import inventory_cycles, summarize_activity


def fills(rows):
    return pd.DataFrame(rows, columns=["date", "market", "units_per_initial_equity", "price", "cost"])


def returns(start="2025-01-01", periods=10):
    return pd.Series(np.resize([.01, -.005], periods), index=pd.date_range(start, periods=periods))


def test_scale_ins_and_partial_exits_form_one_fee_inclusive_cycle():
    ledger = fills([
        ("2025-01-01", "ES", 2, 100, 1),
        ("2025-01-02", "ES", 1, 110, .5),
        ("2025-01-03", "ES", -1, 120, .5),
        ("2025-01-06", "ES", -2, 90, 1),
    ])
    closed, opened = inventory_cycles(ledger)
    assert not opened and len(closed) == 1
    assert closed[0]["gross_pnl"] == -10
    assert closed[0]["cost"] == 3
    assert closed[0]["net_pnl"] == -13
    assert closed[0]["calendar_days"] == 5
    stats = summarize_activity(ledger, returns())
    assert stats["closed_cycles"] == 1
    assert stats["fills_including_resizes"] == 4


def test_reversal_splits_fees_between_old_and_new_cycles():
    ledger = fills([
        ("2025-01-01", "ES", 2, 100, 2),
        ("2025-01-03", "ES", -3, 110, 3),
        ("2025-01-05", "ES", 1, 90, 1),
    ])
    closed, opened = inventory_cycles(ledger)
    assert not opened and len(closed) == 2
    assert [trade["side"] for trade in closed] == ["LONG", "SHORT"]
    assert [trade["cost"] for trade in closed] == [4, 2]
    assert [trade["net_pnl"] for trade in closed] == [16, 18]
    assert sum(trade["cost"] for trade in closed) == ledger.cost.sum()
    cash = -(ledger.units_per_initial_equity * ledger.price).sum() - ledger.cost.sum()
    assert sum(trade["net_pnl"] for trade in closed) == cash


def test_short_scale_and_close_cash_flow():
    ledger = fills([
        ("2025-01-01", "EURUSD", -2, 100, .5),
        ("2025-01-02", "EURUSD", 1, 90, .25),
        ("2025-01-03", "EURUSD", -1, 95, .25),
        ("2025-01-04", "EURUSD", 2, 80, .5),
    ])
    closed, opened = inventory_cycles(ledger)
    assert not opened
    assert closed[0]["gross_pnl"] == 45
    assert closed[0]["net_pnl"] == 43.5


def test_historical_window_sees_open_position_before_later_exit():
    ledger = fills([
        ("2025-01-01", "ES", 1, 100, 1),
        ("2025-01-08", "ES", -1, 200, 1),
        ("2025-01-09", "MNQ", 1, 300, 1),
    ])
    stats = summarize_activity(ledger, returns(), end="2025-01-06")
    prefix = summarize_activity(ledger.iloc[:1], returns(periods=5))
    assert stats == prefix
    assert stats["closed_cycles"] == 0 and stats["open_cycles"] == 1
    assert stats["open_inventory"][0]["market"] == "ES"
    assert stats["open_inventory"][0]["as_of"] == "2025-01-05"
    assert "net_pnl" not in stats["open_inventory"][0]


def test_cross_window_cycle_is_excluded_from_closed_trade_pf():
    ledger = fills([
        ("2025-01-01", "ES", 1, 100, 1),
        ("2025-01-04", "ES", -1, 120, 1),
        ("2025-01-05", "ES", 1, 100, 1),
        ("2025-01-06", "ES", -1, 110, 1),
        ("2025-01-07", "ES", 1, 100, 1),
        ("2025-01-08", "ES", -1, 94, 1),
    ])
    stats = summarize_activity(ledger, returns(), start="2025-01-03")
    assert stats["cross_window_cycles_excluded"] == 1
    assert stats["closed_cycles"] == 2
    assert stats["closed_cycle_profit_factor"] == 1  # 8 / 8; carried profit excluded
    assert stats["median_hold_calendar_days"] == 1
    assert stats["fills_including_resizes"] == 5
    assert stats["daily_profit_factor"] == 2


def test_cross_window_reversal_enters_new_in_window_cycle():
    ledger = fills([
        ("2025-01-01", "ES", 1, 100, 1),
        ("2025-01-04", "ES", -2, 110, 2),
        ("2025-01-06", "ES", 1, 100, 1),
    ])
    stats = summarize_activity(ledger, returns(), start="2025-01-03")
    assert stats["cross_window_cycles_excluded"] == 1
    assert stats["closed_cycles"] == 1
    assert stats["recent_closed_cycles"][0]["side"] == "SHORT"
    assert stats["recent_closed_cycles"][0]["net_pnl"] == 8


def test_open_carried_inventory_is_separate_from_win_rate_and_pf():
    ledger = fills([("2025-01-01", "ES", 1, 100, 1)])
    stats = summarize_activity(ledger, returns(), start="2025-01-03", end="2025-01-06")
    assert stats["closed_cycle_profit_factor"] is None
    assert stats["open_cycles"] == 1
    assert stats["open_inventory"][0]["carried_into_window"]
    assert stats["open_inventory"][0]["calendar_days_held"] == 4


def test_end_is_exclusive_and_rates_do_not_include_unobserved_future():
    ledger = fills([
        ("2025-01-01", "ES", 1, 100, 0),
        ("2025-01-04", "ES", -1, 110, 0),
    ])
    current = summarize_activity(ledger, returns(periods=3))
    future_end = summarize_activity(ledger, returns(periods=3), end="2100-01-01")
    assert current == future_end
    assert current["closed_cycles"] == 0
    assert current["fills_per_year"] == round(365.25 / 3, 1)


def test_same_day_order_is_preserved_and_zero_day_holds_are_explicit():
    ledger = fills([
        ("2025-01-02", "ES", 1, 100, 0),
        ("2025-01-02", "ES", -1, 101, 0),
    ])
    closed, _ = inventory_cycles(ledger)
    assert closed[0]["net_pnl"] == 1
    assert closed[0]["calendar_days"] == 0


def test_empty_inputs_and_no_loss_denominators_are_json_safe():
    empty = summarize_activity(pd.DataFrame(), pd.Series(dtype=float))
    assert empty["closed_cycles"] == empty["open_cycles"] == 0
    assert empty["daily_profit_factor"] is None
    assert empty["fills_per_year"] is None
    all_gains = pd.Series([.01] * 3, index=pd.date_range("2025-01-01", periods=3))
    assert summarize_activity(pd.DataFrame(), all_gains)["daily_profit_factor"] is None


def test_future_price_or_fee_changes_do_not_affect_historical_summary():
    ledger = fills([
        ("2025-01-01", "ES", 1, 100, 1),
        ("2025-01-08", "ES", -1, np.nan, -999),
    ])
    result = summarize_activity(ledger, returns(), end="2025-01-06")
    assert result["open_cycles"] == 1
    with pytest.raises(ValueError):
        inventory_cycles(ledger)


def test_invalid_fill_inputs_fail_explicitly():
    with pytest.raises(ValueError, match="Missing"):
        inventory_cycles(pd.DataFrame({"date": ["2025-01-01"]}))
    with pytest.raises(ValueError, match="positive"):
        inventory_cycles(fills([("2025-01-01", "ES", 1, -100, 1)]))
    with pytest.raises(ValueError, match="zero-unit"):
        inventory_cycles(fills([("2025-01-01", "ES", 0, 100, 1)]))
