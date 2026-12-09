import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openTradeIds, strategyRow, strategyStatus, tradeSummary, openTrades, reasonText, weightText, verdictLine, equityPoints, movers, aiTab } from './aiDetail.js';

test('strategyRow finds by name, null when absent', () => {
  const card = { strategies: [{ strategy: 'a', net: 1 }] };
  assert.equal(strategyRow(card, 'a').net, 1);
  assert.equal(strategyRow(card, 'nope'), null);
  assert.equal(strategyRow(null, 'a'), null);
});

test('strategyStatus: parked wins, then paused, then the badge', () => {
  const badge = { tone: 'success' };
  assert.equal(strategyStatus({ row: { parked: true }, badge, paused: ['x'], name: 'x' }).label, 'Parked');
  assert.equal(strategyStatus({ row: {}, badge, paused: ['x'], name: 'y' }).label, 'Proven');
  assert.equal(strategyStatus({ row: null, badge: null, paused: [] }).label, 'Unproven');
});

test('tradeSummary: open has no net, closed nets costs', () => {
  const o = tradeSummary({ status: 'OPEN', costs: 12 });
  assert.equal(o.open, true);
  assert.equal(o.net, null);
  const c = tradeSummary({ status: 'CLOSED', realized_pnl: 100, costs: 12, entry_at: '2026-10-01T04:00:00Z', exit_at: '2026-10-03T04:00:00Z' });
  assert.equal(c.net, 88);
  assert.equal(c.gross, 100);
  assert.equal(c.held, '2d');
});

test('tradeSummary: return and unrealized', () => {
  const o = tradeSummary({ status: 'OPEN', side: 'BUY', entry_price: 100, quantity: 10, mark: 110, unrealized: 95 });
  assert.equal(o.ret, 0.095);
  assert.equal(o.unrealized, 95);
  const n = tradeSummary({ status: 'OPEN', side: 'BUY', entry_price: 100, quantity: 10 });
  assert.equal(n.ret, null);
  assert.equal(n.unrealized, null);
  assert.equal(tradeSummary({ status: 'OPEN', side: 'SELL', entry_price: 100, quantity: 10, mark: 90 }).ret, 0.1);
  assert.equal(tradeSummary({ status: 'CLOSED', realized_pnl: 300, costs: 10, entry_price: 100, quantity: 10 }).ret, 0.29);
});

test('openTradeIds maps each open trade symbol to its id; no trade -> undefined', () => {
  const ids = openTradeIds([{ id: 'a', symbol: 'TCS', status: 'OPEN' }, { id: 'b', symbol: 'INFY', status: 'OPEN' }, { id: 'c', symbol: 'SBIN', status: 'CLOSED' }]);
  assert.deepEqual(ids, { TCS: 'a', INFY: 'b' });
  assert.equal(ids.SBIN, undefined);
  assert.deepEqual(openTradeIds(null), {});
});

test('openTradeIds drops a symbol with two open trades so the row links to the stock', () => {
  const ids = openTradeIds([{ id: 'a', symbol: 'TCS', status: 'OPEN' }, { id: 'b', symbol: 'TCS', status: 'OPEN' }, { id: 'c', symbol: 'INFY', status: 'OPEN' }]);
  assert.equal(ids.TCS, null);
  assert.equal(ids.INFY, 'c');
});

test('closedTrades: net after charges, newest first, totals', async () => {
  const { closedTrades } = await import('./aiDetail.js');
  const { rows, total, wins } = closedTrades([
    { id: 'a', status: 'CLOSED', exit_at: '2026-10-20T04:00:00Z', quantity: 1, entry_price: 100, realized_pnl: 10, costs: 2 },
    { id: 'b', status: 'CLOSED', exit_at: '2026-10-29T04:00:00Z', quantity: 2, entry_price: 50, net_pnl: -5 },
    { id: 'c', status: 'OPEN', quantity: 1, entry_price: 10 },
  ]);
  assert.deepEqual(rows.map((r) => [r.id, r.net, r.ret]), [['b', -5, -0.05], ['a', 8, 0.08]]);
  assert.equal(total, 3);
  assert.equal(wins, 1);
});

test('openTrades: id and strategy; a symbol with two open trades is absent', () => {
  assert.deepEqual(openTrades([{ id: 'a', symbol: 'X', status: 'OPEN', strategy: 'rotation' }, { id: 'b', symbol: 'Y', status: 'OPEN', strategy: 'chat' }, { id: 'c', symbol: 'Y', status: 'OPEN', strategy: 'rotation' }]), { X: { id: 'a', strategy: 'rotation' } });
});

test('reasonText, weightText, verdictLine', () => {
  assert.equal(reasonText('rotation_top_rank', { week: '2026-W46' }), 'Ranked near the top on momentum for week 46');
  assert.equal(reasonText('rotation_top_rank'), 'Ranked near the top on momentum');
  assert.equal(reasonText('made_up_code'), 'made_up_code');
  assert.match(reasonText('analyst_bullish_verdict'), /analyst/);
  assert.match(reasonText('picks:pullback'), /Picks/);
  assert.equal(weightText(0.125), '12.5% of the book');
  assert.equal(weightText(undefined), null);
  assert.equal(verdictLine({ status: 'Parked' }), 'Parked');
  assert.equal(verdictLine({ status: 'Paused' }), 'Paused: losing over 30+ trades');
  assert.equal(verdictLine({ status: 'Unproven', n: 9 }), 'Unproven · 9 of 100 trades scored · needs 91 more');
  assert.equal(verdictLine({ status: 'Unproven' }), 'Unproven');
  assert.equal(verdictLine({ status: 'Unproven', n: 0 }), 'Unproven · 0 of 100 trades scored · needs 100 more');
  assert.equal(verdictLine({ status: 'Proven', n: 120 }), 'Proven on 120 trades');
});

test('equityPoints, movers, aiTab', () => {
  assert.deepEqual(equityPoints([
    { status: 'CLOSED', exit_at: '2026-11-23T03:50:00Z', realized_pnl: -172.2, costs: 86.51 },
    { status: 'OPEN', exit_at: null, realized_pnl: 0, costs: 20 },
    { status: 'CLOSED', exit_at: '2026-11-10T05:00:00Z', realized_pnl: 300, costs: 10 },
  ]), [{ date: '2026-11-10', net: 290 }, { date: '2026-11-23', net: 31.29 }]);
  assert.deepEqual(movers({ A: { symbol: 'A', quantity: 1, avg_price: 100, unrealized_pnl: 2 }, B: { symbol: 'B', quantity: 1, avg_price: 100, unrealized_pnl: -9 }, C: { symbol: 'C', quantity: 0, avg_price: 1, unrealized_pnl: 50 } }).map((p) => p.symbol), ['B', 'A']);
  assert.equal(aiTab('scoreboard'), 'record'); assert.equal(aiTab('positions'), 'holdings'); assert.equal(aiTab('activity'), 'today'); assert.equal(aiTab('holdings'), 'holdings');
});

test('openTrades omits a symbol held by two open trades', () => {
  const trades = [{ id: 'a', symbol: 'X', status: 'OPEN', strategy: 'r' }, { id: 'b', symbol: 'X', status: 'OPEN', strategy: 'f' }];
  assert.equal(openTrades(trades).X, undefined);
});
