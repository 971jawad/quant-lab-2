'use strict';

const byId = id => document.getElementById(id);
const dash = '—';
const number = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : dash;
const percent = value => Number.isFinite(value) ? number(value) + '%' : dash;
const markets = {XAUUSD: 'Gold', MNQ: 'Nasdaq 100', ES: 'S&P 500', EURUSD: 'EUR/USD',
  USDJPY: 'USD/JPY', WTIUSD: 'WTI crude', JPXJPY: 'Nikkei 225'};
const strategies = {multispeed: 'Multi-horizon trend', buffered: 'Buffered trend',
  weekly: 'Weekly trend', capped: 'Capped trend', smooth: 'Smoothed trend',
  pullback_mix: 'Trend and pullback mix', CASH: 'Cash'};

function cellRow(id, values, right = []) {
  const tr = document.createElement('tr');
  values.forEach((value, i) => {
    const td = document.createElement('td');
    td.textContent = value ?? dash;
    if (right.includes(i)) td.className = 'num';
    tr.append(td);
  });
  byId(id).append(tr);
  return tr;
}

function textNode(id, tag, value, className = '') {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = className;
  byId(id).append(el);
  return el;
}

function daysSinceEtDate(date) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return Infinity;
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone:'America/New_York', year:'numeric', month:'2-digit', day:'2-digit'
  }).formatToParts(new Date());
  const today = Object.fromEntries(parts.map(({type,value}) => [type,value]));
  return (Date.UTC(today.year, Number(today.month) - 1, today.day) -
    Date.parse(date + 'T00:00:00Z')) / 86400000;
}

function plotCurve(points) {
  if (!points?.length) return;
  const vals = [1, ...points.map(p => p.equity)];
  const low = Math.min(...vals) * 0.95, high = Math.max(...vals) * 1.05;
  const x = i => 60 + 960 * i / Math.max(1, points.length - 1);
  const y = v => 235 - 210 * (v - low) / (high - low);
  function svgElement(tag, attrs, content = '') {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs).forEach(([key, val]) => el.setAttribute(key, val));
    el.textContent = content;
    byId('chart').append(el);
  }
  for (let i = 0; i < 4; i++) {
    const value = low + (high - low) * i / 3;
    svgElement('line', {x1:60, x2:1020, y1:y(value), y2:y(value), stroke:'#29414f'});
    svgElement('text', {x:2, y:y(value) + 5, fill:'#a7bbc6', 'font-size':14}, number(value));
  }
  const path = points.map((p, i) => (i ? 'L' : 'M') + x(i) + ',' + y(p.equity)).join(' ');
  svgElement('path', {d:path, stroke:'#71deba', 'stroke-width':2.5, fill:'none'});
  for (const [pos, label, align] of [[60, points[0].date, 'start'], [1020, points.at(-1).date, 'end']]) {
    svgElement('text', {x:pos, y:266, fill:'#a7bbc6', 'font-size':14, 'text-anchor':align}, label);
  }
}

function renderPicks(d, oil) {
  const age = daysSinceEtDate(d.data_as_of);
  const generated = Date.parse(d.generated_utc);
  const hoursSinceGeneration = (Date.now() - generated) / 3600000;
  const expired = !(age >= 0 && age <= 3 && hoursSinceGeneration >= -1 && hoursSinceGeneration <= 72);
  byId('status').textContent = expired ? 'STALE REPORT' : d.operational;
  byId('pick-date').textContent = 'Data through ' + d.data_as_of + ' ET';
  byId('pick-note').textContent = expired
    ? 'Current targets are hidden because the report or price data is out of date. Last recorded price dates appear below.'
    : 'Baseline targets from the latest completed ET session. A blank side or exposure means the market has no current pick.';
  byId('pick-note').className = expired ? 'bad' : '';
  for (const p of d.positions) {
    if (p.market === 'WTIUSD') {
      const age = oil ? daysSinceEtDate(oil.as_of) : Infinity;
      const quoteStatus = age >= 0 && age <= 4 ? 'Reference only' : 'Reference stale or unavailable';
      cellRow('positions', ['WTI oil futures (CL=F)', dash, dash,
        oil ? number(oil.close) : dash, oil?.as_of ?? dash, quoteStatus], [2,3]);
      continue;
    }
    const marketAge = daysSinceEtDate(p.as_of);
    const fresh = !expired && p.fresh === true && marketAge >= 0 && marketAge <= 3;
    const state = expired ? 'Stale report' : !fresh ? 'Stale feed' : p.status;
    const tr = cellRow('positions', [markets[p.market] ?? p.market,
      fresh ? p.side : dash, fresh ? percent(p.next_open_exposure * 100) : dash,
      number(p.last_close, p.market === 'EURUSD' ? 5 : p.market === 'USDJPY' ? 3 : 2), p.as_of, state], [2,3]);
    if (!fresh) tr.lastChild.className = 'bad';
  }
  if (expired) textNode('checks','li','Targets require price data within three ET dates and a report generated in the last 72 hours.','bad');
}

function renderActivity(activity) {
  if (!activity) return;
  const fields = [
    ['Median completed hold', activity.median_hold_calendar_days, ' days', 1],
    ['Completed cycles / year', activity.cycles_per_year, '', 1],
    ['Fills / year incl. resizes', activity.fills_per_year, '', 1],
    ['Completed cycles', activity.closed_cycles, '', 0]
  ];
  if (!fields.some(([,v]) => Number.isFinite(v))) return;
  for (const [label, value, unit, digits] of fields) {
    const div = document.createElement('div');
    const metric = document.createElement('strong'), caption = document.createElement('span');
    metric.textContent = Number.isFinite(value) ? number(value, digits) + unit : dash;
    caption.textContent = label;
    div.append(caption, metric);
    byId('activity').append(div);
  }
  byId('activity').hidden = false;
}

function windowDescription(window) {
  if (!window) return '';
  if (typeof window === 'string') return window;
  if (Array.isArray(window)) return window.filter(Boolean).join(' to ');
  const end = window.end_exclusive ? 'before ' + window.end_exclusive : window.end;
  return [window.start, end].filter(Boolean).join(' to ');
}

async function renderExperiment() {
  const summary = byId('study-summary');
  try {
    const response = await fetch('experiment.json', {cache:'no-store'});
    if (!response.ok) throw new Error('experiment unavailable');
    const exp = await response.json();
    const picker = byId('study-window');
    const options = Array.from(picker.options);
    for (const option of options) option.disabled = !exp.comparisons?.[option.value];
    const first = options.find(opt => !opt.disabled);
    if (!first) throw new Error('comparison missing');
    const name = strategies[exp.selected] ?? exp.selected ?? 'Unspecified policy';
    const admission = exp.promoted ? 'The candidate passed the historical promotion criteria.' :
      'The candidate did not meet every historical promotion criterion.';
    summary.textContent = 'Development data selected ' + name + '. ' + admission +
      ' The picks above come from the baseline.';
    byId('study-date').textContent = exp.as_of ? 'Study through ' + exp.as_of : '';
    const pbo = exp.pbo_development;
    if (pbo) byId('study-pbo').textContent = 'Development PBO: ' +
      percent(pbo.probability * 100) + ' across six candidates and ' + pbo.combinations + ' block splits.';
    function showWindow() {
      const key = picker.value, span = windowDescription(exp.windows?.[key]);
      const descriptions = {
        reserved:'These dates were kept aside until the model choice was locked. A short sample carries substantial uncertainty.',
        reused_oos:'This period follows development. Earlier research already inspected it.',
        validation:'The selector chose a policy using only earlier dates for each fold. The final candidate was selected using data that includes this period.'
      };
      byId('window-note').textContent = [span, descriptions[key]].filter(Boolean).join(' · ');
      const direction = exp.direction?.[key];
      const coin = exp.episode_coin_flip?.[key];
      byId('study-direction').textContent = direction ? name + ' requested direction matched ' +
        direction.correct + '/' + direction.observations + ' open-to-close moves (' +
        percent(direction.accuracy_pct) + '). Always-long matched ' +
        percent(direction.always_long_accuracy_pct) + ' on the same observations.' +
        (coin ? ' Episode randomization rank p = ' + number(coin.rank_p_value, 3) + '.' : '') : '';
      byId('comparison').replaceChildren();
      const labels = {...strategies, baseline:'Published baseline', selected:name, benchmark:'Fixed momentum (same markets)', selector:'Walk-forward selector'};
      const candidates = Object.keys(exp.model_descriptions ?? {}).filter(role => role !== exp.selected);
      for (const role of ['baseline','selector','selected','benchmark', ...candidates]) {
        const m = exp.comparisons[key][role];
        if (!m) continue;
        const sessions = m.days ?? m.n_days;
        const annual = Number.isFinite(sessions) && sessions >= 30;
        cellRow('comparison', [labels[role], sessions, percent(m.total_return_pct),
          percent(m.max_dd_pct), annual ? number(m.sharpe) : dash, annual ? number(m.sortino) : dash,
          annual ? number(m.calmar) : dash, annual ? percent(m.cagr_pct) : dash,
          number(m.closed_cycle_profit_factor), number(m.daily_profit_factor),
          Number.isFinite(m.dsr_4572) ? percent(100 * m.dsr_4572) : dash,
          number(m.t_hac20), number(m.beta_es), number(m.treynor_es, 3)], [1,2,3,4,5,6,7,8,9,10,11,12,13]);
      }
    }
    picker.value = first.value;
    picker.onchange = showWindow;
    showWindow();
    byId('study-details').hidden = false;
  } catch {
    summary.textContent = 'The separate improvement report is currently unavailable. Baseline picks and performance are shown here.';
  }
}

function renderBaseline(d) {
  byId('verdict').textContent = d.verdict;
  const full = d.metrics.full;
  byId('sharpe').textContent = number(full.sharpe);
  byId('cagr').textContent = percent(full.cagr_pct);
  byId('dd').textContent = percent(full.max_dd_pct);
  byId('evaluation').textContent = number(d.metrics.reused_evaluation.sharpe);
  for (const [key,label] of [['development','Development'],['reused_evaluation','Reused evaluation (from July 2022)'],['full','Full simulation']]) {
    const m = d.metrics[key];
    cellRow('metrics', [label, number(m.sharpe), percent(m.cagr_pct), percent(m.max_dd_pct), m.n_days], [1,2,3,4]);
  }
  plotCurve(d.curve);
  for (const [key, label] of [['full','Full sample'],['reused_evaluation','Reused evaluation']]) {
    const evidence = d.evidence?.[key];
    if (!evidence?.sharpe_ci95) continue;
    textNode('evidence','p', label + ' Sharpe has a 95% interval from ' +
      evidence.sharpe_ci95.map(v => number(v)).join(' to ') + '.');
    if (evidence.annual_mean_excess_ci95_pct) textNode('evidence','p',
      'Annual mean excess over fixed momentum was ' + percent(evidence.annual_mean_excess_vs_momentum_pct) +
      ' (95% interval ' + evidence.annual_mean_excess_ci95_pct.map(v => percent(v)).join(' to ') + ').', 'note');
  }
  for (const c of d.checks)
    textNode('checks','li',(c.passed ? 'Pass · ' : 'Attention · ') + c.name, c.passed ? 'good' : 'bad');
  byId('dates').textContent = 'Report generated ' + d.generated_utc + '.';
  for (const note of d.limitations) textNode('limitations','li',note);
  for (const fill of [...d.fills].reverse())
    cellRow('fills', [fill.date, fill.market, number(fill.price,5), percent(fill.target_exposure*100)], [2,3]);
  byId('foot').textContent = 'Input and engine SHA-256 ' + d.input_and_engine_sha256;
}

async function main() {
  try {
    const response = await fetch('data.json', {cache:'no-store'});
    if (!response.ok) throw new Error('The report request returned HTTP ' + response.status + '.');
    const d = await response.json();
    if (d.schema_version !== 2) throw new Error('The report format is unavailable.');
    renderBaseline(d);
    const paper = await fetch('paper.json', {cache:'no-store'})
      .then(response => response.ok ? response.json() : null).catch(() => null);
    renderPicks(d, paper?.oil_reference);
    renderActivity(d.activity);
    byId('loading').hidden = true;
    byId('app').hidden = false;
    await renderExperiment();
  } catch (error) {
    byId('status').textContent = 'REPORT UNAVAILABLE';
    byId('loading').hidden = false;
    byId('loading').className = 'error';
    byId('loading').textContent = error.message;
  }
}
main();
