const id = value => document.getElementById(value);
const number = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : '—';
const percent = value => Number.isFinite(value) ? number(value) + '%' : '—';
const money = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD', maximumFractionDigits: 0});
const colors = {investor: '#a5b5c8', half_kelly: '#ffbc6e', blend_brake: '#73e2ad',
  mix: '#61befa', kelly_brake: '#d7aefa'};

const columns = [
  ['Sessions', m => m.days], ['Ending equity', m => money.format(m.ending_equity)],
  ['Calendar CAGR', m => percent(m.calendar_cagr_pct)], ['Session CAGR', m => percent(m.cagr_pct)],
  ['Max drawdown', m => percent(m.max_dd_pct)], ['Sharpe', m => number(m.sharpe)],
  ['Sortino', m => number(m.sortino)], ['Calmar', m => number(m.calmar)],
  ['Treynor', m => number(m.treynor_es)], ['ES beta', m => number(m.beta_es)],
  ['Approx. DSR', m => percent(m.dsr_4572 == null ? null : 100 * m.dsr_4572)],
  ['Coin-flip p', (_, control) => number(control?.rank_p)],
  ['Daily PF', m => number(m.daily_profit_factor)], ['Cycle PF', m => number(m.closed_cycle_profit_factor)],
  ['HAC t', m => number(m.t_hac20)], ['Directional accuracy', m => percent(m.direction_accuracy_pct)],
  ['Coverage', m => percent(m.direction_coverage_pct)], ['Mean gross target', m => percent(m.mean_gross_pct)]
];

function addRow(body, values) {
  const row = body.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function drawEquity(canvas, paths, names, initial) {
  const {width, height} = canvas.getBoundingClientRect();
  if (width <= 0 || height <= 0) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const keys = Object.keys(names);
  const points = [{date: paths[0].date, ...Object.fromEntries(keys.map(key => [key, initial]))}, ...paths];
  const values = points.flatMap(point => keys.map(key => point[key]));
  const low = Math.min(...values) * .995;
  const high = Math.max(...values) * 1.005;
  const left = 65, right = width - 8, top = 10, bottom = height - 25;
  const toY = value => bottom - (value - low) / (high - low) * (bottom - top);
  ctx.font = '11px system-ui';
  ctx.fillStyle = '#a7bbc6';
  ctx.strokeStyle = '#29414f';
  for (let i = 0; i < 4; i++) {
    const value = low + i * (high - low) / 3;
    const y = toY(value);
    ctx.fillText(money.format(value), 2, y + 3);
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
  }
  ctx.fillText(paths[0].date, left, height - 5);
  ctx.textAlign = 'right';
  ctx.fillText(paths.at(-1).date, right, height - 5);
  for (const key of keys) {
    ctx.strokeStyle = colors[key];
    ctx.lineWidth = key === 'mix' ? 2 : 1.25;
    ctx.beginPath();
    for (const [i, point] of points.entries()) {
      const x = left + i / (points.length - 1) * (right - left);
      if (i === 0) ctx.moveTo(x, toY(point[key]));
      else ctx.lineTo(x, toY(point[key]));
    }
    ctx.stroke();
  }
}

function render(report) {
  const head = id('hybrid-metrics').tHead.insertRow();
  for (const text of ['Policy', ...columns.map(([title]) => title)]) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.textContent = text;
    head.append(th);
  }
  for (const [key, name] of Object.entries(report.names)) {
    const label = document.createElement('span');
    label.style.color = colors[key];
    label.textContent = name;
    id('legend').append(label);
  }

  function scorecard() {
    const window = id('hybrid-window').value;
    const stressed = id('hybrid-stress').checked;
    const mode = stressed ? 'stress' : 'standard';
    const body = id('hybrid-metrics').tBodies[0];
    body.replaceChildren();
    for (const [key, label] of Object.entries(report.names)) {
      const m = report.metrics[key][window][mode];
      const control = stressed ? null : report.coin_flip[key][window];
      addRow(body, [label, ...columns.map(([, format]) => format(m, control))]);
    }
    const meets = Object.keys(report.target_vs_references)
      .filter(key => report.target_vs_references[key][window][mode].meets_both);
    id('hybrid-verdict').textContent = window === 'recent' ? 'The short replay has no annualized verdict.' :
      meets.length ? meets.map(key => report.names[key]).join(', ') + ' reached both historical objectives.' :
        'Neither hybrid reached half Kelly’s CAGR and the blend brake’s drawdown in this window.';
    id('hybrid-curve').hidden = stressed;
    if (!stressed) drawEquity(id('equity'), report.compounding[window], report.names, report.start_cash);
  }

  for (const label of Object.keys(report.excluded_markets)) {
    id('excluded-markets').add(new Option(label === 'None' ? 'Keep all markets' : label, label));
  }
  function universe() {
    const body = id('hybrid-universe');
    body.replaceChildren();
    const rows = report.excluded_markets[id('excluded-markets').value];
    for (const [key, m] of Object.entries(rows)) {
      addRow(body, [report.names[key], money.format(m.ending_equity), percent(m.calendar_cagr_pct),
        percent(m.max_dd_pct), number(m.sharpe), number(m.sortino), number(m.calmar)]);
    }
  }

  const evidence = [
    'Targets, net returns, and market contributions reproduced through three independently truncated histories.',
    'The full-universe run reproduced the earlier reference results.',
    ...Object.entries(report.paired_intervals[report.primary_hybrid]).map(([name, interval]) =>
      'The 50/50 hybrid’s annual mean excess versus ' + report.names[name] + ' was ' +
      percent(interval.annual_mean_excess_vs_momentum_pct) + ' with a descriptive 95% paired block interval of ' +
      interval.annual_mean_excess_ci95_pct.map(percent).join(' to ') + '.')
  ];
  for (const detail of evidence) {
    const item = document.createElement('li');
    item.textContent = detail;
    id('hybrid-evidence').append(item);
  }
  id('hybrid-window').addEventListener('change', scorecard);
  id('hybrid-stress').addEventListener('change', scorecard);
  id('excluded-markets').addEventListener('change', universe);
  window.addEventListener('resize', scorecard);
  id('hybrid-status').textContent = 'Frozen completed data through ' + report.as_of + ' ET.';
  id('hybrid-report').hidden = false;
  scorecard();
  universe();
}

fetch('hybrid-study.json', {cache: 'no-store'}).then(response => {
  if (!response.ok) throw new Error('Report unavailable');
  return response.json();
}).then(render).catch(() => {
  id('hybrid-status').textContent = 'The hybrid compounding study could not load.';
});
