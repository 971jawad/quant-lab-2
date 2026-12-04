const id = value => document.getElementById(value);
const fixed = value => Number.isFinite(value) ? value.toFixed(2) : '—';
const percent = value => Number.isFinite(value) ? fixed(value) + '%' : '—';
const names = {base:'Investor rule', quarter_kelly:'Quarter Kelly', half_kelly:'Half Kelly', full_kelly:'Full Kelly', fixed_1_25:'Fixed 1.25×'};
fetch('kelly-study.json', {cache:'no-store'}).then(response => {
  if (!response.ok) throw new Error('Report unavailable');
  return response.json();
}).then(report => {
  const selected = names[report.selection.selected] ?? 'No sizing rule';
  id('selection').textContent = 'Development selected ' + selected + '. All alternatives are shown.';
  function render() {
    id('rows').replaceChildren();
    const period = id('window').value;
    for (const [name, title] of Object.entries(names)) {
      const pair = report.results[name][period];
      const m = id('stress').checked ? pair.double_cost_extra_delay : pair.metrics;
      const row = id('rows').insertRow();
      for (const value of [title, m.days, percent(m.cagr_pct), percent(m.max_dd_pct), fixed(m.sharpe),
        fixed(m.sortino), fixed(m.calmar), fixed(m.closed_cycle_profit_factor), fixed(m.t_hac20),
        fixed(m.beta_es), fixed(m.treynor_es), percent(m.dsr_approx == null ? null : m.dsr_approx * 100),
        percent(m.dsr_4572 == null ? null : m.dsr_4572 * 100), fixed(pair.metrics.mean_multiplier),
        percent(pair.metrics.pct_at_2x_cap)]) row.insertCell().textContent = value;
    }
  }
  id('window').addEventListener('change', render);
  id('stress').addEventListener('change', render);
  render();
  const paired = report.comparison_to_base;
  id('interval').textContent = paired ? selected + ' achieved ' +
    percent(paired.annual_mean_excess_vs_momentum_pct) + ' annual arithmetic mean excess over the investor rule. The paired 95% block interval is ' +
    paired.annual_mean_excess_ci95_pct.map(percent).join(' to ') + '.' : 'No candidate met the selection criteria.';
  id('status').textContent = 'Data through December 3, 2026.';
  id('report').hidden = false;
}).catch(() => { id('status').textContent = 'The sizing report could not load.'; });
