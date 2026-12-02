import {markets, streamUrl, decodeQuote, quoteStatus, newAccount,
  accountEquity, applyQuote, orderIsEligible} from './live-paper.mjs';

const id = value => document.getElementById(value);
const money = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
const stamp = value => new Date(value).toLocaleString(undefined, {timeZoneName: 'short'});
const quotes = {};
const ids = Object.fromEntries(Object.entries(markets).map(([market, config]) => [config.symbol, market]));
const accountKey = 'quant-lab-2-browser-paper-v1';
const initialEquity = 100_000;
let account = newAccount(initialEquity);
let orders = [];
let targetAvailable = false;
const observedOrders = new Map();
let running = false;
let socket;
let heartbeat;
let retry;
let lastFeed = 'Connecting';
let planStatus = 'Loading recorded targets';
let redrawPending = false;

function cells(body, values) {
  const row = body.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function activeOrder(time) {
  return orders.findLast(order => orderIsEligible(order, time));
}

function paint() {
  const now = Date.now();
  const order = activeOrder(now);
  id('stream-status').textContent = lastFeed;
  const feed = id('stream-quotes');
  feed.replaceChildren();
  for (const [market, config] of Object.entries(markets)) {
    const tick = quotes[market];
    const reference = config.delayed;
    const requested = order?.halted ? 0 : order?.targets?.[market];
    let state = quoteStatus(market, tick, now);
    if (tick && socket?.readyState !== WebSocket.OPEN) state = 'Disconnected';
    cells(feed, [market, config.symbol, tick ? tick.price.toFixed(config.digits) : '—',
      tick ? stamp(tick.time) : '—', tick ? Math.max(0, Math.floor((now - tick.time) / 1000)) + ' s' : '—',
      state, reference ? 'Reference only' : Number.isFinite(requested) ?
        (requested * 100).toFixed(2) + '%' : '—']);
  }

  const upcoming = orders.at(-1);
  if (!targetAvailable || !upcoming) id('stream-plan').textContent = planStatus;
  else if (order) id('stream-plan').textContent = 'Target recorded ' + stamp(order.recorded_utc) +
    ' is eligible. A browser paper fill waits for a fresh tick received after the target and start time.';
  else id('stream-plan').textContent = 'Latest target recorded ' + stamp(upcoming.recorded_utc) +
    ' is eligible from ' + upcoming.eligible_date + ' ET for four calendar dates.';
  const marks = Object.fromEntries(Object.entries(quotes).filter(([market, tick]) =>
    quoteStatus(market, tick, now) === 'Fresh' && socket?.readyState === WebSocket.OPEN));
  const holdings = Object.keys(account.positions);
  const markCount = holdings.filter(market => market in marks).length;
  const equity = accountEquity(account, marks);
  const coverage = id('stream-coverage');
  coverage.textContent = holdings.length ? markCount + '/' + holdings.length + ' positions have a fresh mark. ' +
    (markCount < holdings.length ? 'Equity estimate withheld until all held markets have a fresh mark.' : '') :
    'No positions in this browser account.';
  id('stream-equity').textContent = markCount === holdings.length ? money.format(equity) : '—';
  id('stream-pnl').textContent = markCount === holdings.length ? money.format(equity - initialEquity) : '—';
  id('stream-realized').textContent = money.format(account.realized);
  id('stream-fill-count').textContent = account.fills.length;
  const positions = id('stream-positions');
  positions.replaceChildren();
  for (const market of holdings) {
    const position = account.positions[market];
    const tick = marks[market];
    cells(positions, [market, position.units > 0 ? 'Long' : 'Short', Math.abs(position.units).toFixed(4),
      position.basis.toFixed(markets[market].digits), tick ? tick.price.toFixed(markets[market].digits) : '—',
      tick ? money.format(position.units * (tick.price - position.basis)) : '—']);
  }
  if (!holdings.length) cells(positions, ['No open positions', '—', '—', '—', '—', '—']);

  const fills = id('stream-fills');
  fills.replaceChildren();
  for (const fill of account.fills.slice(-40).reverse()) {
    cells(fills, [stamp(fill.time), stamp(fill.receivedAt), fill.market, fill.action, fill.side,
      fill.price.toFixed(markets[fill.market].digits), Math.abs(fill.change).toFixed(4),
      money.format(fill.fee), money.format(fill.realized)]);
  }
  if (!account.fills.length) cells(fills, ['No fills yet', '—', '—', '—', '—', '—', '—', '—', '—']);
}

function redraw() {
  if (redrawPending) return;
  redrawPending = true;
  setTimeout(() => {
    redrawPending = false;
    paint();
  }, 250);
}

function loadAccount() {
  try {
    const saved = localStorage.getItem(accountKey);
    if (saved) account = JSON.parse(saved);
    id('stream-toggle').disabled = !navigator.locks;
    if (!navigator.locks) id('stream-mode').textContent = 'Paper fills require a browser with Web Locks.';
  } catch {
    id('stream-toggle').disabled = true;
    id('stream-mode').textContent = 'Browser storage is unavailable.';
  }
}

async function refreshOrder() {
  try {
    const response = await fetch('paper.json', {cache: 'no-store'});
    if (!response.ok) throw new Error('Missing target report');
    const report = await response.json();
    const incoming = report.recent_orders ?? (report.latest_order ? [report.latest_order] : []);
    orders = incoming.filter(order => Number.isFinite(Date.parse(order.recorded_utc)))
      .sort((a, b) => Date.parse(a.recorded_utc) - Date.parse(b.recorded_utc));
    const seenAt = Date.now();
    const retained = new Set(orders.map(order => order.recorded_utc));
    for (const key of observedOrders.keys()) {
      if (!retained.has(key)) observedOrders.delete(key);
    }
    for (const order of orders) {
      if (!observedOrders.has(order.recorded_utc)) observedOrders.set(order.recorded_utc, seenAt);
    }
    targetAvailable = true;
    planStatus = 'Waiting for a recorded target.';
  } catch {
    planStatus = 'Target refresh unavailable. Orders are paused until it recovers.';
    targetAvailable = false;
    observedOrders.clear();
  }
  redraw();
}

let armedAt;
async function handleMessage(message) {
  let tick;
  try {
    const data = JSON.parse(message.data);
    if (typeof data.message !== 'string') return;
    tick = decodeQuote(data.message);
  } catch {
    return;
  }
  const market = tick && ids[tick.symbol];
  if (!market || (quotes[market] && quotes[market].time > tick.time)) return;
  quotes[market] = tick;
  const now = Date.now();
  lastFeed = 'Receiving provider quotes';
  if (running && quoteStatus(market, tick, now) === 'Fresh') {
    try {
      await navigator.locks.request(accountKey, () => {
        if (!running || !targetAvailable || document.visibilityState !== 'visible') return;
        const order = activeOrder(tick.time);
        if (!order) return;
        const observedAt = observedOrders.get(order.recorded_utc);
        const saved = localStorage.getItem(accountKey);
        const updated = saved ? JSON.parse(saved) : structuredClone(account);
        const marked = Object.keys(updated.positions).every(name =>
          quoteStatus(name, quotes[name], Date.now()) === 'Fresh');
        // A new order cannot size from incomplete equity marks. An explicit
        // flatten is allowed when a valid quote exists for the position itself.
        if (!marked && !order?.halted && order?.targets?.[market] !== 0 &&
            updated.orders[order.recorded_utc] === undefined) return;
        const applied = updated.applied[market];
        applyQuote(updated, market, tick, Date.now(), order, Math.max(armedAt, observedAt), quotes);
        if (updated.applied[market] !== applied) localStorage.setItem(accountKey, JSON.stringify(updated));
        account = updated;
      });
    } catch {
      running = false;
      id('stream-mode').textContent = 'Paper fills paused because local storage could not be saved.';
      id('stream-toggle').textContent = 'Start browser paper';
    }
  }
  redraw();
}

function connect() {
  clearTimeout(retry);
  clearInterval(heartbeat);
  if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
  const connection = new WebSocket(streamUrl);
  socket = connection;
  lastFeed = 'Connecting';
  connection.addEventListener('open', () => {
    const subscribe = () => {
      if (connection.readyState === WebSocket.OPEN) connection.send(JSON.stringify({subscribe: Object.keys(ids)}));
    };
    subscribe();
    heartbeat = setInterval(subscribe, 15_000);
    lastFeed = 'Connected · waiting for quotes';
    redraw();
  });
  connection.addEventListener('message', event => {
    if (connection === socket) void handleMessage(event);
  });
  connection.addEventListener('close', () => {
    if (connection !== socket) return;
    clearInterval(heartbeat);
    lastFeed = 'Disconnected · retrying';
    retry = setTimeout(connect, 10_000);
    redraw();
  });
  redraw();
}

id('stream-toggle').addEventListener('click', () => {
  running = !running;
  armedAt = Date.now();
  id('stream-toggle').textContent = running ? 'Pause browser paper' : 'Start browser paper';
  id('stream-mode').textContent = running ?
    'Armed in this visible tab. Filling eligible targets as fresh quotes arrive.' :
    'Paper fills paused. Quotes keep updating.';
});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') armedAt = Date.now();
});
window.addEventListener('storage', event => {
  if (event.key === accountKey && event.newValue) {
    account = JSON.parse(event.newValue);
    redraw();
  }
});
loadAccount();
paint();
connect();
void refreshOrder();
setInterval(refreshOrder, 60_000);
setInterval(redraw, 1000);
