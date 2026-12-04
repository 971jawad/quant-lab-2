const id = value => document.getElementById(value);
const fixed = value => Number.isFinite(value) ? value.toFixed(2) : '—';
const percent = value => Number.isFinite(value) ? fixed(value) + '%' : '—';

const titles = {
  baseline: 'Published baseline', fixed_momentum: 'Fixed 313-session momentum',
  dual: '20 / 60 momentum', breakout: '55 / 20 channel breakout', pullback: 'Trend pullback',
  slow: '126 / 252 slow trend', equity_guard: 'Equity drift guard', diversified_guard: 'Diversified price guard',
  logistic_1: 'Logistic, one session', logistic_5: 'Logistic, five sessions',
  boosted_1: 'Boosted trees, one session', boosted_5: 'Boosted trees, five sessions',
  team_rules: 'Trader + investor', team_all: 'Trader + investor + ML', team_agreement: 'Agreement filter'
};
const families = {trader: 'Trader', investor: 'Investor', machine_learning: 'ML', team: 'Team'};

function render(report) {
  const family = {};
  for (const [name, members] of Object.entries(report.families)) {
    for (const member of members) family[member] = families[name];
  }
  const selection = report.lock.candidate;
  id('team-summary').textContent = selection ?
    'Development selected ' + titles[selection] + '. All ' + report.alternatives +
      ' configurations are shown alongside the two benchmarks.' :
    'None of the policies qualified on development data. All comparisons are shown.';

  function fillTable() {
    const window = id('team-window').value;
    const stressed = id('team-stress').checked;
    const results = stressed ? report.stress : report.policies;
    const tbody = id('team-rows');
    tbody.replaceChildren();
    const reference = results.baseline[window];
    id('team-window-note').textContent = reference.days + ' sessions · ' +
      (stressed ? 'Third available open and twice the modeled costs' : 'Second available open and standard modeled costs');
    for (const name of ['baseline', 'fixed_momentum', ...Object.keys(family)]) {
      const result = results[name][window];
      const direction = result.direction;
      const row = tbody.insertRow();
      for (const value of [
        titles[name] + (selection === name ? ' (selected)' : ''), family[name] ?? 'Benchmark',
        percent(result.total_return_pct), percent(result.cagr_pct), percent(result.max_dd_pct),
        fixed(result.sharpe), fixed(result.sortino), fixed(result.calmar),
        fixed(result.closed_cycle_profit_factor), fixed(result.t_hac20),
        percent(result.dsr_4572 != null ? result.dsr_4572 * 100 : null),
        direction && direction.scored ? percent(direction.accuracy_pct) + ' (' +
          direction.correct + '/' + direction.scored + ')' : '—',
        percent(direction?.always_long_pct), percent(direction?.coverage_pct)
      ]) row.insertCell().textContent = value;
    }
  }

  id('team-window').addEventListener('change', fillTable);
  id('team-stress').addEventListener('change', fillTable);
  fillTable();
  id('team-pbo').textContent = 'Estimated development PBO across the ' + report.alternatives +
    ' alternatives was ' + percent(report.pbo.probability * 100) + '.';
  const paired = report.selected_uncertainty.fixed_momentum;
  if (paired) {
    const interval = paired.annual_mean_excess_ci95_pct;
    id('team-interval').textContent = 'Selected policy’s annual mean excess over fixed momentum was ' +
      percent(paired.annual_mean_excess_pct) + '. Its 95% paired block interval runs from ' +
      percent(interval[0]) + ' to ' + percent(interval[1]) + '.';
  }
  const nullTest = report.selected_episode_coin_flip.reused;
  if (nullTest) id('team-null').textContent = 'Selected policy’s reused-period return ranked at p = ' +
    fixed(nullTest.rank_p_value) + ' against ' + nullTest.null_paths +
    ' cost-aware randomized direction paths. This comparison is conditional on model selection.';
  id('team-status').textContent = 'Data through ' + report.as_of + ' ET.';
  id('team-result').hidden = false;
}

fetch('team-ml.json', {cache:'no-store'})
  .then(response => {
    if (!response.ok) throw new Error('Report unavailable');
    return response.json();
  })
  .then(render)
  .catch(() => {id('team-status').textContent = 'The research report could not load.';});
