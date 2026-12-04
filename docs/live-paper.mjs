export const markets = {
  XAUUSD: {symbol: 'GC=F', cost: .45, digits: 2, delayed: true},
  MNQ: {symbol: 'NQ=F', cost: 1.62, digits: 2, delayed: true},
  ES: {symbol: 'ES=F', cost: .62, digits: 2, delayed: true},
  EURUSD: {symbol: 'EURUSD=X', cost: .00018, digits: 5},
  USDJPY: {symbol: 'JPY=X', cost: .025, digits: 3},
  JPXJPY: {symbol: '^N225', cost: 20, digits: 2, delayed: true},
  'WTI reference': {symbol: 'CL=F', digits: 2, delayed: true}
};
export const streamUrl = 'wss://streamer.finance.yahoo.com/?version=2';
const NEW_YORK = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit'
});

function etDate(time) {
  return NEW_YORK.format(time);
}

export function orderAgeDays(order, time) {
  if (!order || !/^\d{4}-\d{2}-\d{2}$/.test(order.eligible_date)) return NaN;
  return (Date.parse(etDate(time)) - Date.parse(order.eligible_date)) / 86400000;
}

export function orderIsEligible(order, time) {
  const age = orderAgeDays(order, time);
  return age >= 0 && age <= 3 && time > Date.parse(order.recorded_utc);
}

// PricingData protobuf carried as Base64 in the Yahoo stream. Decode only
// fields used here, skipping other known wire types without a CDN dependency.
export function decodeQuote(encoded) {
  const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  let offset = 0;
  function readVarint() {
    let value = 0n;
    for (let shift = 0n; shift < 70n; shift += 7n) {
      if (offset >= bytes.length) throw new Error('Truncated quote');
      const b = bytes[offset++];
      value |= BigInt(b & 127) << shift;
      if (b < 128) return value;
    }
    throw new Error('Invalid quote varint');
  }
  const tick = {};
  while (offset < bytes.length) {
    const tag = Number(readVarint());
    const field = tag >>> 3;
    const wire = tag & 7;
    if (wire === 0) {
      const n = readVarint();
      if (field === 3) tick.time = Number((n >> 1n) ^ -(n & 1n));
      if (field === 7) tick.marketHours = Number(n);
    } else if (wire === 2) {
      const size = Number(readVarint());
      if (offset + size > bytes.length) throw new Error('Truncated quote');
      if (field === 1) tick.symbol = new TextDecoder().decode(bytes.subarray(offset, offset + size));
      offset += size;
    } else if (wire === 5) {
      const value = view.getFloat32(offset, true);
      if (field === 2) tick.price = value;
      offset += 4;
    } else if (wire === 1) {
      offset += 8;
    } else {
      throw new Error('Unsupported quote field');
    }
  }
  if (offset > bytes.length || !tick.symbol || !Number.isFinite(tick.time) ||
      !Number.isFinite(tick.price) || tick.price <= 0) return null;
  return tick;
}

export function quoteStatus(market, tick, now) {
  if (!tick) return 'Waiting for quote';
  const age = now - tick.time;
  if (age < -2000) return 'Invalid timestamp';
  if (markets[market].delayed) return 'Reference only';
  if (age > 30_000) return 'Stale or delayed';
  if (tick.marketHours !== 1) return 'Outside regular session';
  return 'Fresh';
}

export function newAccount(initialEquity) {
  return {initialEquity, cash: initialEquity, realized: 0, positions: {},
    fills: [], applied: {}, orders: {}};
}

export function accountEquity(account, quotes = {}) {
  return Object.entries(account.positions).reduce((equity, [market, position]) =>
    equity + position.units * (quotes[market]?.price ?? position.mark), account.cash);
}

export function applyQuote(account, market, tick, now, order, observedAt, quotes = {}) {
  if (!markets[market] || quoteStatus(market, tick, now) !== 'Fresh' ||
      !orderIsEligible(order, tick.time) || !Number.isFinite(observedAt) || tick.time < observedAt) return null;
  const key = order.recorded_utc;
  if (account.applied[market] && Date.parse(account.applied[market]) >= Date.parse(key)) return null;
  const requested = order.halted ? 0 : order.targets?.[market];
  if (!Number.isFinite(requested) || Math.abs(requested) > 2) return null;

  const price = Number(tick.price.toFixed(markets[market].digits));
  const equity = account.orders[key] ?? accountEquity(account, quotes);
  if (!(price > 0 && equity > 0)) return null;
  account.orders[key] = equity;
  account.applied[market] = key;

  const position = account.positions[market] ?? {units: 0, basis: price};
  const units = equity * requested / price;
  const change = units - position.units;
  if (Math.abs(change) < 1e-10) return null;
  const rate = markets[market].cost;
  const fee = Math.abs(change) * rate;
  const reduces = position.units * change < 0;
  const closed = reduces ? Math.min(Math.abs(change), Math.abs(position.units)) : 0;
  const realized = closed * (Math.sign(position.units) * (price - position.basis) - rate);
  account.realized += realized;
  account.cash -= change * price + fee;

  if (units === 0) {
    delete account.positions[market];
  } else {
    let basis = position.basis;
    if (position.units === 0 || units * position.units < 0) {
      basis = price + Math.sign(units) * rate;
    } else if (!reduces) {
      basis = (Math.abs(position.units) * basis +
        Math.abs(change) * (price + Math.sign(units) * rate)) / Math.abs(units);
    }
    account.positions[market] = {units, basis, mark: price};
  }

  const action = units === 0 ? 'Close' : position.units === 0 ? 'Open' :
    units * position.units < 0 ? 'Reverse' : 'Resize';
  const fill = {market, action, side: change > 0 ? 'Buy' : 'Sell',
    time: tick.time, receivedAt: now, order: key, price, fee, change, realized};
  account.fills.push(fill);
  return fill;
}
