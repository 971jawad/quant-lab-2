"""Comparable descriptive metrics for aligned simulated return streams."""
import numpy as np
import pandas as pd

from .metrics import deflated_sharpe


def hac_t(values, lag=20):
    x = np.asarray(values, dtype=float)
    centered = x - x.mean()
    lag = min(lag, len(x) - 1)
    long_variance = centered @ centered / len(x)
    for k in range(1, lag + 1):
        covariance = centered[k:] @ centered[:-k] / len(x)
        long_variance += 2 * (1 - k / (lag + 1)) * covariance
    if long_variance <= 1e-20:
        return None
    return float(x.mean() / np.sqrt(long_variance / len(x)))


def equity_benchmark(data, index):
    price = data['ES'].close
    levels = price.reindex(index.union(price.index)).sort_index().ffill().reindex(index)
    return levels.pct_change(fill_method=None).where(index <= price.index[-1])


def score(returns, benchmark, periods_per_year, trials, fills=None):
    """Zero cash rate; ES buy-and-hold beta on the common dates. Returns are net if inputs are net."""
    r = pd.Series(returns, dtype=float).dropna()
    if not np.isfinite(r).all() or (r <= -1).any() or r.index.has_duplicates:
        raise ValueError('Invalid return stream')
    result = dict.fromkeys(['total_return_pct','max_dd_pct','sharpe','sortino','calmar','cagr_pct',
                            't_hac20','t_iid','dsr_approx','dsr_4572','daily_profit_factor',
                            'beta_es','treynor_es','closed_cycle_profit_factor'])
    result.update(days=len(r), start=str(r.index[0].date()) if len(r) else None,
                  end=str(r.index[-1].date()) if len(r) else None, dsr_trials=trials)
    if r.empty:
        return result
    equity = (1+r).cumprod()
    drawdown = (equity/equity.cummax().clip(lower=1)-1).min()
    result.update(total_return_pct=100*(equity.iloc[-1]-1),max_dd_pct=100*drawdown)
    losses = -r.clip(upper=0).sum()
    if losses > 0:
        result['daily_profit_factor'] = r.clip(lower=0).sum()/losses
    if fills is not None:
        from .trade_stats import summarize_activity
        a = summarize_activity(fills,r)
        for k in ('closed_cycle_profit_factor','closed_cycles','median_hold_calendar_days','cycles_per_year','fills_per_year','fill_days','cross_window_cycles_excluded'):
            result[k] = a[k]
        from .trade_stats import inventory_cycles
        closed,_ = inventory_cycles(fills[pd.to_datetime(fills.date) <= r.index[-1]] if len(fills) else fills)
        included = [x['net_pnl'] for x in closed if pd.Timestamp(x['entry_date']) >= r.index[0]]
        result['winning_cycles_pct'] = np.mean(np.asarray(included)>0)*100 if included else None
    if len(r) >= 30 and r.std() > 1e-12:
        scale = np.sqrt(periods_per_year)
        annual = equity.iloc[-1]**(periods_per_year/len(r))-1
        down = np.sqrt(r.clip(upper=0).pow(2).mean())
        result.update(sharpe=r.mean()/r.std()*scale, sortino=r.mean()/down*scale if down else None,
                      calmar=annual/abs(drawdown) if drawdown < 0 else None,cagr_pct=annual*100,
                      t_hac20=hac_t(r), t_iid=r.mean()/r.std()*np.sqrt(len(r)))
        if len(r) >= 60:
            result.update(dsr_approx=deflated_sharpe(r,trials),dsr_4572=deflated_sharpe(r,4572))
        if benchmark is not None:
            paired = pd.concat([r.rename('r'),benchmark.rename('market')],axis=1,join='inner').dropna()
            if len(paired) >= 30 and paired.market.var() > 1e-14:
                beta = paired.r.cov(paired.market)/paired.market.var()
                result['beta_es'] = beta
                if abs(beta)>=.05:
                    result['treynor_es'] = paired.r.mean()*periods_per_year/beta
    return {k:(round(float(v),6) if isinstance(v,(float,np.floating)) and np.isfinite(v) else None if isinstance(v,(float,np.floating)) else v) for k,v in result.items()}
