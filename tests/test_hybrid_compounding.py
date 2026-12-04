import pandas as pd
import pytest

from run_hybrid_compounding import compound, objective


def test_calendar_compounding_uses_the_full_elapsed_window_and_starting_equity():
    returns = pd.Series(0., index=pd.bdate_range("2020-01-01", "2020-12-31"))
    returns.iloc[0] = -.1
    returns.iloc[-1] = .2
    result = compound(returns)
    assert result["ending_equity"] == pytest.approx(108_000)
    assert result["calendar_days"] == 366
    assert result["decline_pct"] == pytest.approx(-10.)
    assert result["calendar_cagr_pct"] == pytest.approx((1.08 ** (365.2425 / 366) - 1) * 100)


def test_hybrid_gate_requires_half_kelly_return_and_blend_drawdown_together():
    def row(cagr, dd):
        return {"calendar_cagr_pct": cagr, "max_dd_pct": dd}

    inputs = {
        name: {w: {condition: row(cagr, dd) for condition in ("standard", "stress")}
               for w in ("development", "reused", "recent")}
        for name, cagr, dd in (("half_kelly", 11., -9.), ("blend_brake", 9., -7.), ("mix", 11.5, -7.5))
    }
    inputs["mix"]["recent"]["standard"]["calendar_cagr_pct"] = None
    result = objective(inputs, "mix")
    assert not result["reused"]["standard"]["meets_both"]
    assert result["reused"]["standard"]["cagr_diff_pp_vs_half_kelly"] == .5
    assert result["recent"]["standard"]["meets_both"] is None
