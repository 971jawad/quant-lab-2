'use strict';

const id = (value) => document.getElementById(value);
const number = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : '—';
const percent = (value) => Number.isFinite(value) ? number(value) + '%' : '—';
const usd = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
const cash = (value) => Number.isFinite(value) ? usd.format(value) : '—';

function addRow(table, values) {
  const row = id(table).insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function setEmpty(table, columns, message) {
  const cell = id(table).insertRow().insertCell();
  cell.colSpan = columns;
  cell.textContent = message;
}

function addMetric(label, value) {
  const card = document.createElement('div');
  card.className = 'card';
  const caption = document.createElement('span');
  caption.textContent = label;
  const metric = document.createElement('strong');
  metric.textContent = value;
  card.append(caption, metric);
  id('paper-metrics').append(card);
}

async function renderPaper() {
  const response = await fetch('paper.json', {cache: 'no-store'});
  if (!response.ok) throw new Error('The paper account has not published yet.');
  const report = await response.json();
  const m = report.metrics;
  const accountStatus = m.days ? m.days + ' settled trading dates' : 'Awaiting the first eligible completed trading date';
  id('paper-status').textContent = accountStatus + ' · Updated ' +
    new Date(report.generated_utc).toLocaleString(undefined, {timeZoneName: 'short'});
  id('execution').textContent = report.execution;
  for (const [label, value] of [
    ['Account equity', cash(m.equity)], ['Net P&L', cash(m.net_pnl)],
    ['Closed-cycle P&L', cash(m.realized_closed_cycles_pnl)], ['Open marked P&L', cash(m.open_marked_pnl)],
    ['Directional accuracy', m.direction_total ? percent(m.direction_accuracy_pct) + ' (' + m.direction_correct + '/' + m.direction_total + ')' : 'Pending'],
    ['Largest drawdown', percent(m.max_dd_pct)], ['Profitable days', percent(m.win_day_pct)],
    ['Profit factor (daily)', number(m.daily_profit_factor)], ['Average winning day', cash(m.average_profit_day)],
    ['Average losing day', cash(m.average_loss_day)], ['Worst day', cash(m.worst_day)],
    ['Longest losing streak', number(m.max_consecutive_losing_days, 0)],
    ['Fills per date incl. resizes', number(m.average_daily_fills)],
    ['Daily Sharpe', number(m.daily_sharpe, 3)], ['Daily Sortino', number(m.daily_sortino, 3)]
  ]) addMetric(label, value);
  const order = report.latest_order;
  id('order-stamp').textContent = order ? 'Recorded ' + order.recorded_utc + '. Eligible from ' +
    order.eligible_date + ' ET. Data through ' + order.model_data_as_of + '.' : 'Waiting for a recorded target.';
  for (const [market, counts] of Object.entries(report.direction_by_market)) {
    const exposure = order?.targets[market];
    addRow('paper-targets', [market, exposure == null ? 'UNAVAILABLE' : exposure > 0 ? 'LONG' :
      exposure < 0 ? 'SHORT' : 'FLAT', exposure == null ? '—' : percent(exposure * 100),
      counts.correct + ' / ' + counts.total]);
  }
  const oil = report.oil_reference;
  id('oil-quote').textContent = oil ? oil.label + ' · ' + oil.symbol + ' · ' + number(oil.close) +
    ' as of ' + oil.as_of + '. Historical WTIUSD has an incompatible feed.' :
    'WTI futures reference is temporarily unavailable. Historical WTIUSD is retired.';
  for (const day of report.days.slice(-30).reverse()) {
    const scored = day.markets.filter(market => market.direction_correct != null);
    addRow('paper-days', [day.date, cash(day.net_pnl), percent(day.return * 100), cash(day.equity),
      percent(day.drawdown * 100), scored.filter(market => market.direction_correct).length + ' / ' + scored.length,
      day.markets_missing.join(', ') || '—']);
    for (const row of day.markets) {
      addRow('paper-markets', [day.date, row.market, row.action, row.direction, number(row.open, 5),
        number(row.close, 5), number(row.units_change, 4), cash(row.fees), cash(row.net_pnl),
        row.direction_correct == null ? '—' : row.direction_correct ? 'Yes' : 'No']);
    }
  }
  for (const row of report.closed_cycles.slice(-30).reverse()) {
    addRow('paper-cycles', [row.market, row.side, row.entry_date, number(row.entry_price, 5), row.exit_date,
      number(row.exit_price, 5), row.calendar_days, cash(row.net_pnl)]);
  }
  for (const row of report.open_inventory) {
    addRow('paper-open', [row.market, row.side, row.entry_date, number(row.last_close, 5), row.mark_date, cash(row.net_marked_pnl)]);
  }
  if (!id('paper-days').rows.length) setEmpty('paper-days', 7, 'No settled dates yet.');
  if (!id('paper-markets').rows.length) setEmpty('paper-markets', 10, 'No marked positions yet.');
  if (!id('paper-cycles').rows.length) setEmpty('paper-cycles', 8, 'No completed positions yet.');
  if (!id('paper-open').rows.length) setEmpty('paper-open', 6, 'No open positions.');
  id('paper-app').hidden = false;
}

renderPaper().catch(error => { id('paper-status').textContent = error.message; });
