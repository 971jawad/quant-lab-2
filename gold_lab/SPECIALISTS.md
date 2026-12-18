# Gold Lab V5 | window and regime specialists

Run from gold_lab with Python 3.12, NumPy, pandas, pyarrow, SciPy, scikit-learn and curl. Use the same directory for all three data downloads. The archive omits third-party raw market files. Download scripts use Hugging Face main branches and may receive revised data.

    python get_metals.py /tmp/metals
    python get_reserve.py /tmp/metals
    python get_ticks.py /tmp/metals
    python quotes.py /tmp/metals
    python specialist.py /tmp/metals
    OPENBLAS_NUM_THREADS=1 python specialist_stats.py
    python specialist_check.py
    python memory.py

## Reading the results

Results.csv in specialists reports $10,000 fixed-notional dollar outcomes, compounded drawdown and annualized ratios. Weeks end Friday and include partial weeks. Weekdays with no signal or no eligible entry count as flat. Active counts nonzero returns. Per-side fees are in basis points. K0625, K125 and K25 designate 1/16, 1/8 and 1/4 Kelly. The final digit (1 or 4) indicates selection cost. Equal uses identical selections. Model numbers 240, 525, 630 and 780 are minutes after midnight in New York. Tree2 and tree8 refer to forecast thresholds of 2 and 8 basis points. All tree depths are two. Boosting uses 35 trees, shrinkage 0.04 and minimum leaf size 25. The single tree requires 30 training observations per leaf.

Four disjoint 90-minute windows enter one minute after decisions with prior completed bars. Returns use scheduled time exits or the next available exit open. Earlier research found harmful session interactions, so each window has its own fit. Macro changes lag seven calendar days. Relative gold/silver momentum, 15 and 120 minute gold returns, volatility and acceleration are inputs. Expansion exceeds the prior rolling 75th volatility percentile. Remaining observations split by sharp sign reversal, strong trend or range. Annual expanding fits start with 2018–20. February–September 2026 is a reused later evaluation, not a pristine holdout. Rules and model choices have been informed by earlier tests. No parameter grid can exhaust all combinations.

The five event series use separate standardized Ridge fits on surprise or surprise plus recent reaction and interaction. Actual and forecast records are assumed to correspond to 08:30 New York announcements on the printed date. The archive has placeholder timestamps, possible revisions and ends in March 2025. Only eligible subsequent windows are considered. Economic-event tests do not overlap the Tickmill sample.

## Execution and sizing

Quote replay uses actual historical Tickmill bid and ask snapshots, not broker fills. Tickmill clock is inferred as New York plus seven hours and checked against OANDA minute changes. First quote within ten seconds at each boundary. Four-window comparison uses 124 complete dates of 129, introducing missing-data selection risk. Mid uses midpoint, spread uses quoted sides alone, observed adds one bp per side, gated also skips entry over 0.30 bp spread. Double adds another estimated spread and another bp per side. No depth, latency beyond recorded delays or impact claim. No backfilling 2021–24 spreads from 2025.

Quarterly selectors from 2023 use up to 756 earlier weekdays. Require positive mean after a 0.75 standard error deduction, 20 nonzero days and positive cumulative return at twice the selection fee. Greedily select up to one per window with pairwise absolute correlation below 0.5. Correlation is a diversification screen, not proof of independence. Half-diagonal covariance shrinkage, ridge regularization, 50% sleeve cap for Kelly, gross cap 100%. Low-cost and conservative screens are separate. The Kelly fractions can converge when caps bind. No new account or promotion.

Bootstrap.csv uses 3,000 circular moving-block replicates up to 20 days and a normal-tail Bonferroni diagnostic across reported tests. Paired gains vs pooled models can reflect reduced turnover. Sensitivity.csv removes the three strongest weeks as a concentration diagnostic. Weekly.csv provides auditable calendar returns. All research is retrospective.
