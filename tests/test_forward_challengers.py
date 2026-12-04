import pandas as pd
import pytest

from run_forward_challengers import CANDIDATES, INCUMBENT, NAMES, annual_selector, paired_paths
from run_forward_paper import ADDED, capture_orders, load_state
from run_paper import initial_state, settle


def test_selection_excludes_post_cutoff_and_last_five_sessions():
    index = pd.date_range("2019-01-01", "2022-07-05")
    returns = pd.DataFrame({name: [.002, -.001] * (len(index) // 2) + [.002] * (len(index) % 2)
                            for name in CANDIDATES}, index=index)
    frames = {name: pd.DataFrame({"ES": i / 10}, index=index) for i, name in enumerate(CANDIDATES)}
    _, baseline = annual_selector(frames, returns)
    assert baseline[0]["last_training_date"] == "2022-06-25"
    returns.loc["2022-06-26":, "slow_trend"] = .8
    _, changed = annual_selector(frames, returns)
    assert changed == baseline


def test_paired_bootstrap_uses_same_dates_and_counts_initial_drawdown():
    frames = pd.DataFrame({INCUMBENT: [-.2, .05], "identical": [-.2, .05]})
    report = paired_paths(frames, 2, paths=200)
    assert report["identical"]["beats_incumbent_pct_paths"] == 0
    assert report["identical"]["equity_median"] == pytest.approx(84_000)
    assert report["identical"]["drawdown_p95_pct"] == pytest.approx(20)


def test_forward_orders_cannot_fill_past_opens_and_preserve_first_signal():
    index = pd.to_datetime(["2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"])
    bars = pd.DataFrame({"open": 100., "high": 110., "low": 95., "close": 105.}, index=index)
    targets = {INCUMBENT: pd.DataFrame({"ES": [.25]}, index=index[:1])}
    accounts = {INCUMBENT: initial_state()}
    account = accounts[INCUMBENT]
    now = pd.Timestamp("2026-12-04T06:00Z")
    capture_orders(accounts, targets, {"ES": bars.iloc[:1]}, INCUMBENT, now)
    targets[INCUMBENT].iloc[0, 0] = .10
    capture_orders(accounts, targets, {"ES": bars.iloc[:1]}, INCUMBENT, now + pd.Timedelta(hours=2))
    assert len(account["orders"]) == 1
    assert account["orders"][0]["targets"]["ES"] == .25
    settle(account, {"ES": bars}, pd.Timestamp("2026-12-07T06:00Z"), rebalance_band=.03, circuit_breaker=True)
    assert not account["days"]
    settle(account, {"ES": bars}, pd.Timestamp("2026-12-08T06:00Z"), rebalance_band=.03, circuit_breaker=True)
    assert account["days"][0]["date"] == "2026-12-06"
    assert account["days"][0]["markets"][0]["open"] == 100.
    assert account["days"][0]["markets"][0]["units"] == 250.
import json



def test_lineup_expansion_preserves_existing_orders_and_starts_new_accounts_flat(tmp_path):
    path = tmp_path / "forward_paper.json"
    original = {name: initial_state() for name in NAMES}
    original[INCUMBENT]["orders"].append({"recorded_utc": "2026-12-04T06:00:00Z"})
    path.write_text(json.dumps({"protocol_sha256": "original", "accounts": original}))
    state = load_state(path, "original", "expanded")
    assert {name: state["accounts"][name] for name in NAMES} == original
    assert all(not state["accounts"][name]["orders"] and not state["accounts"][name]["days"] for name in ADDED)
    path.write_text(json.dumps(state))
    assert load_state(path, "original", "expanded") == state
    with pytest.raises(ValueError, match="frozen protocols"):
        load_state(path, "original", "changed")
