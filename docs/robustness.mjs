const id = value => document.getElementById(value);
const number = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : '—';
const percent = (value, digits = 2) => Number.isFinite(value) ? number(value, digits) + '%' : '—';
const probability = value => value == null ? '—' : percent(value * 100);

const columns = [
  ['Sessions', m => m.days], ['Net return', m => percent(m.total_return_pct)],
  ['CAGR', m => percent(m.cagr_pct)], ['Drawdown', m => percent(m.max_dd_pct)],
  ['Sharpe', m => number(m.sharpe)], ['Sortino', m => number(m.sortino)],
  ['Calmar', m => number(m.calmar)], ['Treynor', m => number(m.treynor_es)],
  ['Approx. DSR', m => probability(m.dsr_4572)], ['Coin-flip p', (_, coin) => number(coin?.rank_p)],
  ['Daily PF', m => number(m.daily_profit_factor)], ['Cycle PF', m => number(m.closed_cycle_profit_factor)],
  ['HAC t', m => number(m.t_hac20)], ['Direction', m => percent(m.direction_accuracy_pct)],
  ['Always long', m => percent(m.direction_always_long_pct)], ['Coverage', m => percent(m.direction_coverage_pct)],
  ['Win rate (cycles)', m => percent(m.winning_cycles_pct)], ['Beta to ES', m => number(m.beta_es)],
  ['Annual vol.', m => percent(m.ann_vol_pct)], ['Worst session', m => percent(m.worst_session_pct)],
  ['Fills / year', m => number(m.fills_per_year, 1)], ['Mean gross target', m => percent(m.mean_gross_pct)]
];

function addRow(body, values) {
  const row = body.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function render(report) {
  const chosen = report.manifest.selected;
  const names = report.policies;
  id('selection').textContent = 'Development selected ' + names[chosen] + '.';
  const improvements = Object.entries(report.dominance)
    .filter(([, values]) => values.investor.both && values.investor_half_kelly.both)
    .map(([name]) => names[name]);
  id('dominance').textContent = improvements.length
    ? improvements.join(', ') + ' improved the full metric panel against both main references in both periods.'
    : 'No tested policy improved the full metric panel against both main references in both periods.';
  const head = id('metrics').tHead.insertRow();
  for (const text of ['Policy', ...columns.map(([title]) => title)]) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.textContent = text;
    head.append(th);
  }

  function scorecard() {
    const window = id('window').value;
    const stressed = id('stress').checked;
    const body = id('metrics').tBodies[0];
    body.replaceChildren();
    for (const [key, name] of Object.entries(names)) {
      const cell = report.metrics[key][window];
      const scores = stressed ? cell.stress : cell.standard;
      const coin = stressed ? null : report.coin_flip[key][window];
      addRow(body, [name + (key === chosen ? ' (selected)' : ''),
        ...columns.map(([, format]) => format(scores, coin))]);
    }
  }

  for (const fold of report.folds) {
    addRow(id('folds'), [fold.start_decision, fold.last_training_return, names[fold.policy]]);
  }
  const interval = report.paired_intervals[chosen]?.investor;
  id('paired').textContent = interval
    ? 'Selected policy’s annual mean excess over the investor guard was ' +
      percent(interval.annual_mean_excess_vs_momentum_pct) +
      '. The descriptive 95% paired block interval runs from ' +
      interval.annual_mean_excess_ci95_pct.map(x => percent(x)).join(' to ') + '.'
    : 'The investor guard was the selection fallback.';
  const coin = report.coin_flip[chosen].reused;
  id('coin').textContent = 'Selected policy coin-flip rank p was ' + number(coin.rank_p) +
    ' against ' + coin.paths + ' cost-aware randomized paths in historical OOS.';
  id('pbo').textContent = 'Development PBO across the six new policies was ' + probability(report.pbo) + '.';

  for (const [key, name] of Object.entries(names)) id('diagnostic').add(new Option(name, key));
  id('diagnostic').value = chosen;
  function diagnostics() {
    const policy = id('diagnostic').value;
    id('markets').replaceChildren();
    id('regimes').replaceChildren();
    for (const [market, value] of Object.entries(report.market_contributions_pct[policy])) {
      addRow(id('markets'), [market, percent(value)]);
    }
    for (const [regime, value] of Object.entries(report.regimes[policy])) {
      addRow(id('regimes'), [regime, value.days, percent(value.mean_session_pct, 3)]);
    }
  }

  id('window').addEventListener('change', scorecard);
  id('stress').addEventListener('change', scorecard);
  id('diagnostic').addEventListener('change', diagnostics);
  scorecard();
  diagnostics();
  id('status').textContent = 'Frozen completed data through ' + report.manifest.as_of + ' ET.';
  id('report').hidden = false;
}

fetch('robustness-study.json', {cache: 'no-store'}).then(response => {
  if (!response.ok) throw new Error('Report unavailable');
  return response.json();
}).then(render).catch(() => {
  id('status').textContent = 'The portfolio study could not load.';
});
