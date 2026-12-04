# Hybrid compounding study

Declared December 4, 2026 before running hybrid simulations. Use the frozen six-market dataset at commit f6a5efe, through December 3, 2026. Historical dates were already available to previous research. Chronological testing checks decision timing but cannot recover an independent holdout from this history.

## Comparison

Reproduce the investor guard, the investor guard with half Kelly sizing, and the 75/25 long-only investor/trader blend with a volatility brake. Test two fixed recipes.

1. **50/50 hybrid.** Average the final target exposures of investor half Kelly and the existing 75/25 blend with a volatility brake, then execute the net orders as one portfolio.
2. **Half Kelly with a volatility brake.** Multiply the final half-Kelly targets by the already defined 21/126-session volatility brake calculated on the standalone investor guard's returns through the preceding session.

Both rules use the same 35% single-market, 60% equity-group and 120% gross target caps, 3%-of-equity resize band, portfolio risk halt and execution at the second observed market open. Compare with double costs and a third-open delay using the same decisions. The 50/50 hybrid is primary. Report both regardless of outcome and retain the recipes for the full replay. The test does not select a winner on historical OOS or change model settings across calendar slices.

## Measurement and bias checks

- Development is January 2019 through June 2022. Historical OOS is July 2022 through November 13, 2026. Also report the November 14–December 3 replay. Simulate continuously and rebase each window's equity to $100,000 to compare growth on identical dates. This is a rebased simulation with continuous inventory and risk state. Calendar CAGR uses the elapsed calendar days of each window. Report existing session-based CAGR separately for comparison with earlier studies, and omit both for periods under 30 observations.
- Report gross exposure, CAGR, ending equity, drawdown, Sharpe, Sortino, Calmar, profit factors, HAC t-stat, equity beta, Treynor, directional hit rate and coverage, and approximate DSR at two and 4,572 trials. Publish paired 20-session block intervals for mean return differences versus both main references. Test each policy against 99 seeded episode sign-randomization controls conditional on its full target path. These controls change short constraints, preserve target magnitudes and use the same modeled fees, fill rules and risk halt.
- Audit target, realized-return and contribution prefix invariance using independent reruns truncated at three historical dates. Reproduce the earlier reference results. Apply all exposure caps to every target. Kelly uses the original estimator, which can incorporate returns known at the decision close. Volatility brakes use only prior completed portfolio sessions. Orders cannot execute at the decision close.
- Stress market dependence by leaving out each of the six markets in turn, then both ES and MNQ together. Omitted markets occupy cash slots, with no risk-weight redistribution at the per-market step. Recompute sizing, shadow returns, Kelly and brakes without those markets. Compare the same five policies within every reduced universe. These are sensitivity checks, not evidence of a survivorship-bias-free universe. The source universe was chosen retrospectively and lacks a point-in-time inventory of failed, delisted or unavailable instruments. FX, futures, and market fees remain proxies; financing and impact remain unmodeled.
- A hybrid matches both objectives only if its CAGR reaches investor half Kelly and its drawdown is no deeper than the original blend brake on the identical historical OOS window. Report attainment in development and stress as well. Individual trade-offs may be informative. Independent forward observations are required before claiming a durable edge or changing paper execution.
