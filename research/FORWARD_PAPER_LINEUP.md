# Expanded forward paper lineup

The original walk-forward backtest and its six paper accounts retain their frozen rules, state, and dates. The added accounts use the published strategy formulas and the same prospective settlement policy as the original accounts. Each begins with $100,000 of simulated capital and its own first timestamped order. Use only completed, committed market bars to generate targets. Do not backfill fills or returns. Compare accounts on overlapping settled dates when their starts differ.

The additions preserve previously published strategy choices and meaningful comparisons:

- Investor guard, the development selection from the trader, investor and ML study.
- Investor fixed 1.25×, the fixed sizing rule selected on development data.
- Long-only 75/25 trader/investor blend, the development selection from the blend study.
- 75/25 blend with volatility brake, the prior low-drawdown reference.
- Signed trader/investor blend with half Kelly, a higher-compounding comparator.
- The earlier 50/50 exposure hybrid pairing investor half Kelly with the braked 75/25 blend.
- The older 35% cap across ES, MNQ and JPXJPY, the development selection from the robustness study.
- Trader/investor/ML agreement, the team study's low-drawdown comparator. Its original quarterly models refit only on training labels observable before the embargo. The team signal is rebuilt from completed bars.

The shared baseline also continues in its own ledger. The browser compares only the EUR/USD and USD/JPY sleeves on fresh provider ticks, with separately stored accounts and modeled costs. FX-only effects and browser activation timing can differ from the shared six-market daily results.
