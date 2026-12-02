import test from 'node:test';
import assert from 'node:assert/strict';
import {accountEquity, applyQuote, decodeQuote, newAccount, orderIsEligible, quoteStatus} from '../docs/live-paper.mjs';

const now = Date.parse('2026-12-03T13:00:00Z');
const order = {eligible_date: '2026-12-03', recorded_utc: '2026-12-02T11:35:00Z',
  targets: {EURUSD: .10, USDJPY: .05, ES: .05}, halted: false};
const tick = {symbol: 'EURUSD=X', time: now, price: 1.0, marketHours: 1};

test('validates the exact ET eligible date and order age', () => {
  assert.equal(orderIsEligible(order, Date.parse('2026-12-03T04:59:59Z')), false);
  assert.equal(orderIsEligible(order, Date.parse('2026-12-03T05:00:00Z')), true);
  assert.equal(orderIsEligible(order, Date.parse('2026-12-07T05:00:00Z')), false);
});

test('rejects a stale, unverified, pre-observation or reference-only fill', () => {
  const account = newAccount(100_000);
  assert.equal(quoteStatus('EURUSD', {...tick, time: now-30_001}, now), 'Stale or delayed');
  assert.equal(applyQuote(account, 'EURUSD', {...tick, time: now-30_001}, now, order, now-40_000), null);
  assert.equal(applyQuote(account, 'EURUSD', {...tick, marketHours: 2}, now, order, now-1000), null);
  assert.equal(applyQuote(account, 'EURUSD', tick, now, order, now+1), null);
  assert.equal(applyQuote(account, 'ES', {...tick, price: 5500}, now, order, now-10), null);
  assert.equal(account.fills.length, 0);
});

test('fills and closes once per order with fees and correct marked P&L', () => {
  const account = newAccount(100_000);
  const open = applyQuote(account, 'EURUSD', tick, now, order, now-1);
  assert.equal(open.action, 'Open');
  assert.equal(open.change, 10_000);
  assert.ok(Math.abs(open.fee - 1.8) < 1e-8);
  assert.equal(applyQuote(account, 'EURUSD', tick, now, order, now-1), null);
  assert.ok(Math.abs(accountEquity(account, {EURUSD: {price: 1.01}}) - 100_098.2) < 1e-8);
  const later = Date.parse('2026-12-04T15:00:00Z');
  const halt = {recorded_utc: '2026-12-03T14:00:00Z', eligible_date: '2026-12-04', halted: true};
  const close = applyQuote(account, 'EURUSD', {...tick, time: later, price: 1.01}, later, halt, later-1);
  assert.equal(close.action, 'Close');
  assert.ok(Math.abs(close.realized - 96.4) < 1e-8);
  assert.ok(Math.abs(accountEquity(account) - 100_096.4) < 1e-8);
  assert.equal(Object.keys(account.positions).length, 0);
});

test('safe quote parser reads Yahoo signed milliseconds and rejects truncated fields', () => {
  // Yahoo wire types: length-delimited ID, float32 price, signed int64 time.
  const id = Buffer.from('EURUSD=X');
  const price = Buffer.alloc(4);
  price.writeFloatLE(1.125);
  let time = BigInt(now) << 1n;
  const bytes = [];
  while (time >= 128n) {
    bytes.push(Number(time & 127n) | 128);
    time >>= 7n;
  }
  bytes.push(Number(time));
  const full = Buffer.concat([Buffer.from([10,id.length]), id, Buffer.from([21]), price,
    Buffer.from([24,...bytes,56,1])]).toString('base64');
  assert.deepEqual(decodeQuote(full), {...tick, price: 1.125});
  assert.throws(() => decodeQuote(Buffer.from([10,100,0]).toString('base64')), /Truncated/);
});
