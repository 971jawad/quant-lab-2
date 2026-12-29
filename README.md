# Quant Lab 2

An independent audit and repair of [971jawad/quant-lab](https://github.com/971jawad/quant-lab), based on commit `943f322`. The original repository is unchanged.

**What it does:** builds daily research targets, simulates next-open execution with transaction costs and marked-to-market P&L, checks data integrity, and generates a dashboard.

**Does it have an edge?** A durable tradable edge is **not established**. In the corrected nine-leg simulation through 2026-11-13, full-sample Sharpe is **0.36**, CAGR **2.47%**, and maximum drawdown **−20.90%**. The reused July 2022 onward evaluation has Sharpe **0.97**. The full-sample Sharpe's descriptive 95% block-bootstrap interval is **−0.21 to 0.91**, and excess return over simple momentum is not statistically distinguished from zero. See [AUDIT.md](AUDIT.md) for interpretation and limitations.

These are a new simulation, not a revalidation of the original ten-leg champion. The unverified event leg is excluded. The code places no orders and these figures do not include verified financing, borrow, futures rolls, real broker fills, or interest on cash. No pristine holdout remains in the existing data.

[New York gold paper comparison](https://971jawad.github.io/quant-lab-2/gold-ny/) tracks V12 and GVZ sizing in isolated simulated accounts. [Forward test rules](gold_lab/NY_PAPER.md)

## Run locally

Python 3.12 is the tested runtime. No credentials or network access are needed for an offline rebuild.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-lock.txt
python -m pytest -q
python run_quant_lab2.py
python verify_quant_lab2.py
# Optional browser check: install Chromium with python -m playwright install chromium
python tests/browser_smoke.py
python -m http.server 8765 --directory docs
```

Open `http://localhost:8765`. Serve the directory over HTTP; opening the HTML directly cannot reliably fetch its JSON report.

The report is written to `docs/data.json`. Detailed returns, market contributions, target history, simulated fills and the benchmark are written to `artifacts/`. Build and verification commands exit nonzero on accounting failures. `--require-fresh` also fails on stale inputs or a risk halt.

## Refresh external data

```bash
python run_live_update.py
python run_refresh_cot.py
python run_quant_lab2.py --record-snapshot
python verify_quant_lab2.py
```

Each refresh preserves existing completed observations. A refused source returns nonzero; you can still rebuild an honestly degraded report from valid available data. As of this audit, six of seven price feeds update. WTI remains stale because its Yahoo return correlation fails the guard (0.336 versus the 0.70 minimum). Do not weaken that guard to make the report green.

The COT refresher updates the table the model actually consumes, using the consolidated Nasdaq contract code. Survey dates still lack verified historical release timestamps. The model's default Tuesday + 6 day availability assumption is explicitly provisional.

The refresh is scheduled at 06:17 UTC every day, after the preceding ET calendar day has finished. A second scheduled run at 13:43 UTC covers missed runs and late feeds. The workflow tests before building, saves the ledgers and dashboard data, and surfaces source failures. A separate GitHub Actions workflow publishes the dashboard to Pages.

## Design and evidence

- [Audit, measured results and outstanding issues](AUDIT.md)
- [Quant Lab 2 model specification](research/QUANT_LAB2_SPEC.md)
- `qlab/production.py`: causal decisions, execution, costs, allocation and risk state
- `qlab/evidence.py`: descriptive paired block-bootstrap checks
- `tests/`: accounting, chronology, data integrity and regression coverage
- `verify_quant_lab2.py`: independent report/artifact reconciliation
- `requirements-lock.txt`: tested dependency versions

`run_ensembler.py`, `build_site.py` and `run_verify.py` now invoke the new pipeline/checks. Legacy pick/trade exporters are retired because their reconstructed history was misleading. Other `run_*.py`, `results*`, weights, and older `research/` reports remain **historical research material**, not certified outputs of Quant Lab 2. Their old performance claims do not carry over. The old README is retained in `research/README_original.md`; the full original code remains in Git history.

The code inherited the original project's MIT licence declaration. Market data remains subject to its providers' terms.

## Forward paper account

The [published dashboard](https://971jawad.github.io/quant-lab-2/) links to the
[paper account](https://971jawad.github.io/quant-lab-2/paper.html) and the
[14-strategy paper comparison](https://971jawad.github.io/quant-lab-2/forward.html#paper-accounts).
The shared paper accounts run on GitHub without a browser session. The workflow records
each account's first target, UTC timestamp and input fingerprint for each New York date.
A baseline trade becomes eligible at
the start of the next ET date. Settlement waits one additional day for late
vendor bars. The account starts with $100,000 of simulated capital and no
prior inventory. The [comparison accounts](research/FORWARD_PAPER_LINEUP.md) become
eligible two ET dates after recording. The ledgers preserve recorded targets and
settled entries across reruns.

Paper marks and fills use raw Yahoo proxy bar prices plus modeled entry and exit
costs. The backtest uses legacy-spliced prices for continuity. The paper account
uses fractional proxy units and does not connect to a broker. Directional
accuracy is measured on active positions from the bar's open to its close.
Flat, tied-price and missing observations are excluded from that denominator.
Daily P&L includes overnight gaps, close marks and fees. The dashboard reports
closed-cycle P&L and marked open-cycle P&L separately. Missing quotes hold the
last valid mark, with the missing observations visible in the daily ledger.

The open-to-close forecast interval differs from the P&L interval. Earlier
entry prices, inventory, gaps, resizes and trade costs all affect account P&L.
The ledger publishes both figures. Oil is displayed using a current CL=F
reference quote. The legacy WTIUSD CFD ended in 2023 and failed its proposed
splice at 0.336 correlation against a 0.70 minimum. CL=F does not generate
paper trades or extend the legacy historical series.

## Strategy evidence

See the [research comparison](https://971jawad.github.io/quant-lab-2/#experiment),
[per-market scorecard](https://971jawad.github.io/quant-lab-2/strategy-scorecard.csv),
and [archived results](https://971jawad.github.io/quant-lab-2/legacy-scorecard.csv).
The scorecard includes return, Sharpe, Sortino, Calmar, autocorrelation-adjusted
t-statistic, daily and completed-cycle profit factor, and ES beta and Treynor.
Each market row describes its allocated contribution within the portfolio.
The archive carries the original metrics where available and may contain
overlapping tests and legacy execution assumptions. Archived series-specific
definitions vary. A blank means the necessary input or sample is unavailable.

The exact rule and promotion criteria are in
[the experiment protocol](research/IMPROVEMENT_PROTOCOL.md). The review before
execution used the stitched annual selector for the 2017–2021 validation
gate, since final-candidate selection used development data through June 2022.
The short reserved replay begins on November 14, 2026. Only the paper ledger
records decisions before their eligible session. Both the archived evaluation
and recent replay are retained with their dates and sample sizes.

The historical study also reports a ten-block development CSCV over the six
candidates, a 199-path randomized direction comparison, double-cost and
one-session-delay stress tests, and two daily ATR exit policies for each of
EURUSD and USDJPY. The ATR study uses a 2 ATR initial stop, a daily-close
3 ATR trail, with and without a 3R target. Gap exits use the observed open
and ambiguous OHLC bars resolve stop first. Actual intraday path, contract
ticks, executable spreads, futures rolls, and point-in-time COT release
timestamps remain research dependencies. The experiment leaves the baseline
paper policy fixed. See `docs/experiment.json` for all results and limitations.

## Intraday paper trading

The [intraday page](https://971jawad.github.io/quant-lab-2/live.html) connects
to the public Yahoo Finance price stream from the browser. It shows provider
timestamps and quote ages. EUR/USD and USD/JPY can drive simulated entries,
resizes, reversals, and exits for eligible recorded targets. The tab must be
visible and armed, and the source quote must be at most 30 seconds old and
at or after the time this browser received the target and was armed. A
market whose quote is absent, delayed, or outside the regular session cannot
generate a fill. The remaining symbols are references only.

The intraday account starts at $100,000 and saves its paper tape and Start or
Pause preference locally in the browser. The per-market paper status explains
what a quote or target needs before it can fill. Reference markets show the
last available dated close if the stream has not sent a quote. The account
uses modeled costs and fractional proxy units. The shared
account and directional scoring continue on the daily workflow. Closing the
tab pauses intraday trading. Unattended real-time paper execution requires a
persistent runner, a server-side ledger, and a feed with real-time coverage
and permission for all intended instruments.

## Trader, investor and machine-learning study

The [team study](https://971jawad.github.io/quant-lab-2/team-ml.html) compares
13 price-based tactical, longer-horizon, supervised learning and combined
policies. See the [frozen protocol](research/TEAM_ML_PROTOCOL.md) for timing,
label purging, costs and evidence limits. Reproduce using a detached worktree
at the input commit listed in `docs/team-ml-selection.json`:

```bash
git worktree add --detach /tmp/quant-lab-team-input f6a5efe
python run_team_ml.py --root /tmp/quant-lab-team-input
```

The runner rebuilds baseline artifacts inside the input checkout, then writes
the team scorecard and results under `docs/`. The shared paper rule stays
fixed during this research.

## Portfolio robustness study

The [robustness scorecard](https://971jawad.github.io/quant-lab-2/robustness.html)
compares six fixed alternatives with five prior policies. It shows the
development period, a fixed-choice historical OOS period, a short replay,
and an annual walk-forward selector. Each policy has an execution stress,
a cost-aware randomized direction control, and market and regime diagnostics.
The input was already available to prior research. See the
[declared protocol](research/ROBUSTNESS_PROTOCOL.md) for exact rules.

Reproduce independently with a detached worktree at the pinned input commit.

```bash
git worktree add --detach /tmp/quant-lab-robustness-input f6a5efe
python run_robustness_study.py --input /tmp/quant-lab-robustness-input
```

## Hybrid compounding study

The [hybrid comparison](https://971jawad.github.io/quant-lab-2/hybrid.html)
rebases five simulated portfolios to $100,000 on identical dates. It shows
calendar and session CAGR, drawdown, stress execution, and market exclusion
checks. See the [declared protocol](research/HYBRID_COMPOUNDING_PROTOCOL.md).

```bash
git worktree add --detach /tmp/quant-lab-hybrid-input f6a5efe
python run_hybrid_compounding.py --input /tmp/quant-lab-hybrid-input
```
