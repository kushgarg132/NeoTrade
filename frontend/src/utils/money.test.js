import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nextSort, sortHoldings, topMovers, whyLine, MARKET_WHY, mixFrom } from './money.js';

const rows = [
  { symbol: 'A', last_price: 110, close_price: 100, quantity: 10, value: 1100, weight_pct: 20, pnl_pct: 0.1 },
  { symbol: 'B', last_price: 190, close_price: 200, quantity: 100, value: 19000, weight_pct: 60, pnl_pct: -0.05 },
  { symbol: 'C', value: 500, weight_pct: 5 },
  { symbol: 'D', last_price: 50, close_price: 49, quantity: 1, value: 50, weight_pct: 1, pnl_pct: 0.3 },
];

test('sortHoldings by key, missing figures last, input untouched', () => {
  assert.deepEqual(sortHoldings(rows, 'value').map((r) => r.symbol), ['B', 'A', 'C', 'D']);
  assert.deepEqual(sortHoldings(rows, 'pnl').map((r) => r.symbol), ['D', 'A', 'B', 'C']);
  assert.deepEqual(sortHoldings(rows, 'day').map((r) => r.symbol), ['A', 'D', 'B', 'C']);
  assert.equal(rows[0].symbol, 'A');
});

test('topMovers ranks by rupee move and skips unpriced rows', () => {
  const m = topMovers(rows, 3);
  assert.deepEqual(m.map((r) => r.symbol), ['B', 'A', 'D']);
  assert.equal(m[0].day_rupees, -1000);
  assert.ok(Math.abs(m[0].day_pct + 0.05) < 1e-9);
});

test('whyLine: headline, then verdict reason, then the market fallback', () => {
  assert.equal(whyLine({ news: { headline: 'Q2 profit up 12%' }, reason_codes: ['uptrend'] }), 'Q2 profit up 12%');
  assert.match(whyLine({ reason_codes: ['nope', 'below_200dma'] }), /200-day/);
  assert.equal(whyLine({}), MARKET_WHY);
  assert.equal(MARKET_WHY, 'Moved with the market');
});

import { allocation, driverRows } from './money.js';

test('allocation keeps the largest weights and folds the rest into Others', () => {
  const rows = [{ symbol: 'A', weight_pct: 50 }, { symbol: 'B', weight_pct: 30 }, { symbol: 'C', weight_pct: 15 }, { symbol: 'D', weight_pct: 5 }, { symbol: 'X' }];
  assert.deepEqual(allocation(rows, 2), [{ label: 'A', pct: 50 }, { label: 'B', pct: 30 }, { label: '2 others', pct: 20 }]);
  assert.deepEqual(allocation(rows.slice(0, 2), 6).map((r) => r.label), ['A', 'B']);
});

test('driverRows lists gainers then losers, scaled to the biggest', () => {
  const r = driverRows({ top: [{ symbol: 'W', contribution: 1910 }], bottom: [{ symbol: 'M', contribution: -3982 }] });
  assert.deepEqual(r.map((x) => x.symbol), ['W', 'M']);
  assert.equal(r[1].share, 1);
  assert.ok(Math.abs(r[0].share - 1910 / 3982) < 1e-9);
  assert.deepEqual(driverRows(undefined), []);
});

test('sortHoldings asc: smallest first, missing figures still last', () => {
  const known = sortHoldings(rows, 'value').filter((r) => typeof r.value === 'number').map((r) => r.symbol);
  assert.deepEqual(sortHoldings(rows, 'value', 'asc').slice(0, known.length).map((r) => r.symbol), [...known].reverse());
});

test('nextSort reverses the same column and starts another biggest first', () => {
  assert.deepEqual(nextSort({ key: 'value', dir: 'desc' }, 'value'), { key: 'value', dir: 'asc' });
  assert.deepEqual(nextSort({ key: 'value', dir: 'asc' }, 'value'), { key: 'value', dir: 'desc' });
  assert.deepEqual(nextSort({ key: 'value', dir: 'asc' }, 'pnl'), { key: 'pnl', dir: 'desc' });
});

test('mixFrom prefers the live holdings, so Your mix matches the Holdings tab', () => {
  const stored = { count: 2, top_symbol: 'OLD', top_pct: 25.13, top5_pct: 90 };
  const concentration = { top_symbol: 'NEW', top_pct: 25.16, top5_pct: 91, sectors: [] };
  const holdings = [{ symbol: 'NEW' }, { symbol: 'B' }, { symbol: 'C' }];
  assert.deepEqual(mixFrom(stored, { concentration, holdings }), { ...concentration, count: 3 });
});

test('mixFrom keeps the stored mix until the live holdings arrive, or when they have no prices', () => {
  const stored = { count: 2, top_symbol: 'OLD', top_pct: 25.13 };
  assert.equal(mixFrom(stored, null), stored);
  assert.equal(mixFrom(stored, { concentration: { top_symbol: null, top_pct: null }, holdings: [] }), stored);
  assert.equal(mixFrom(undefined, null), undefined);
});

import { dayTotals } from './money.js';

test('dayTotals: percent of the last close value, unpriced rows left out', () => {
  const t = dayTotals([
    { value: 1100, quantity: 10, last_price: 110, close_price: 100 },
    { value: 900, quantity: 10, last_price: 90, close_price: 100 },
    { value: 1050, quantity: 10, last_price: 105, close_price: 100 },
    { value: 5000 }, // a fund with no day price must not dilute the percent
  ]);
  assert.equal(t.change, 50);
  assert.ok(Math.abs(t.pct - 50 / 3000) < 1e-9);
  assert.deepEqual([t.up, t.down], [2, 1]);
  assert.deepEqual(dayTotals([{ value: 5000 }]), { change: null, pct: null, up: 0, down: 0 });
});

test('names sort A to Z on the first tap, a fund by the name it shows', () => {
  assert.deepEqual(nextSort({ key: 'value', dir: 'desc' }, 'name'), { key: 'name', dir: 'asc' });
  const r = [{ symbol: 'TCS' }, { symbol: 'INF1', kind: 'MF', name: 'Parag Parikh' }, { symbol: 'BEL' }];
  assert.deepEqual(sortHoldings(r, 'name', 'asc').map((x) => x.symbol), ['BEL', 'INF1', 'TCS']);
});
