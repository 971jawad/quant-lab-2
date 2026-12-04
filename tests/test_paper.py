import pandas as pd
import pytest

from run_paper import capture_order, initial_state, reference_closes, settle, summarize


def bars(opens, closes):
    return pd.DataFrame({"open": opens, "close": closes},
                        index=pd.date_range("2026-01-05", periods=len(opens)))


def test_reference_closes_survive_outages_without_rolling_back_or_including_fx():
    quotes = {"XAUUSD": bars([110, 111], [111, 112]), "EURUSD": bars([1.1], [1.11])}
    closes = reference_closes(quotes)
    assert closes == {"XAUUSD": {"symbol":"GC=F", "close":112., "as_of":"2026-01-06"}}
    assert reference_closes({"XAUUSD": bars([109], [110])}, closes) == closes
    assert reference_closes({}, closes) == closes


def test_forward_orders_cannot_fill_before_recorded_day_ends():
    state = initial_state()
    report = {"positions": [{"market":"EURUSD","as_of":"2026-01-04","fresh":True,"next_open_exposure":.1}],
              "data_as_of":"2026-01-04","input_and_engine_sha256":"abc","risk":{"halted":False}}
    capture_order(state, report, pd.Timestamp("2026-01-05T06:00Z"))
    capture_order(state, report, pd.Timestamp("2026-01-05T12:00Z"))
    assert len(state["orders"]) == 1
    assert state["orders"][0]["eligible_date"] == "2026-01-06"
    quotes = {"EURUSD": bars([1.1,1.2,1.3], [1.2,1.3,1.4])}
    settle(state, quotes, pd.Timestamp("2026-01-07T06:00Z"))
    assert state["days"] == []
    settle(state, quotes, pd.Timestamp("2026-01-08T06:00Z"))
    m = state["days"][0]["markets"][0]
    assert state["days"][0]["date"] == "2026-01-06"
    assert m["open"] == 1.2 and m["close"] == 1.3
    assert m["direction_correct"] is True
    result = summarize(state, quotes)
    assert result["metrics"]["net_pnl"] == pytest.approx(m["units"] * (.1-.00018))
    assert result["metrics"]["open_marked_pnl"] == pytest.approx(result["metrics"]["net_pnl"])


def test_halt_closes_with_gap_cost_and_ignores_reruns():
    state = initial_state()
    for date, halted in [("2026-01-04",False),("2026-01-05",True)]:
        capture_order(state,{"positions":[{"market":"EURUSD", "as_of":date,"fresh":True,"next_open_exposure":.1}],
                             "data_as_of":date,"input_and_engine_sha256":"123","risk":{"halted":halted}},
                      pd.Timestamp(date + "T12:00Z"))
    quotes = {"EURUSD":bars([1.,.9],[1.1,.8])}
    now = pd.Timestamp("2026-01-08T06:00Z")
    settle(state,quotes,now)
    settle(state,quotes,now)
    summary = summarize(state,quotes)
    assert len(state["days"]) == 2
    assert summary["metrics"]["direction_total"] == 1
    closed = summary["closed_cycles"][0]
    assert closed["entry_price"] == 1. and closed["exit_price"] == .9
    assert summary["metrics"]["net_pnl"] == pytest.approx(closed["net_pnl"])
    assert summary["metrics"]["open_marked_pnl"] == 0.
