import { test } from 'node:test';
import assert from 'node:assert/strict';
import { groupActivity, sources, tally, todayRows, tradeFor } from './activity.js';

const now = new Date('2026-10-30T12:00:00Z');
const rows = [
  { at: '2026-10-29T03:50:00Z', status: 'REFUSED', source: 'engine', symbol: 'ZYD' },
  { at: '2026-10-30T05:00:00Z', status: 'FILLED', source: 'picks', symbol: 'BEL' },
  { at: '2026-10-30T04:00:00Z', status: 'REFUSED', source: 'engine', symbol: 'GLEN' },
  { at: '2026-10-20T04:00:00Z', status: 'SENT', source: 'news', symbol: 'X' },
];
const shape = (g) => g.map(([d, list]) => [d, list.map((r) => r.symbol)]);

test('grouped by IST day, newest first; oldest flips', () => {
  assert.deepEqual(shape(groupActivity(rows, {}, now)), [['Today', ['BEL', 'GLEN']], ['Yesterday', ['ZYD']], ['20 OCT 2026', ['X']]]);
  assert.deepEqual(shape(groupActivity(rows, { sort: 'oldest' }, now))[0], ['20 OCT 2026', ['X']]);
});

test('filters by status and source', () => {
  assert.deepEqual(shape(groupActivity(rows, { status: 'REFUSED' }, now)), [['Today', ['GLEN']], ['Yesterday', ['ZYD']]]);
  assert.deepEqual(shape(groupActivity(rows, { source: 'picks' }, now)), [['Today', ['BEL']]]);
  assert.deepEqual(groupActivity(rows, { status: 'FILLED', source: 'engine' }, now), []);
});

test('sources present and a day tally', () => {
  assert.deepEqual(sources(rows).map(([v]) => v), ['all', 'engine', 'news', 'picks']);
  assert.equal(tally(rows.slice(0, 3)), '1 filled · 2 refused');
  assert.equal(tally([]), '');
});

import { foldRefusals } from './activity.js';

test('foldRefusals keeps fills in order and names the commonest refusal reason', () => {
  const rows = [{ status: 'REFUSED', reason: 'parked' }, { status: 'FILLED', symbol: 'A' }, { status: 'REFUSED', reason: 'parked' }, { status: 'REFUSED', reason: 'cap' }];
  const f = foldRefusals(rows);
  assert.deepEqual(f.shown.map((r) => r.symbol), ['A']);
  assert.equal(f.refused.length, 3);
  assert.deepEqual([f.reason, f.reasonCount], ['parked', 2]);
  assert.deepEqual(foldRefusals([{ status: 'FILLED' }]).reason, null);
});

test('todayRows keeps rows on now\'s IST date', () => {
  const at = ['2026-12-07T18:45:00Z', '2026-12-07T04:00:00Z'];
  assert.deepEqual(todayRows(at.map((a) => ({ at: a })), new Date('2026-12-07T10:00:00Z')).map((r) => r.at), [at[1]]);
});

test('tradeFor matches a FILLED row to its trade by symbol, strategy and fill time', () => {
  const trades = [{ id: 't', symbol: 'Z', strategy: 'rotation', side: 'BUY', entry_at: '2026-11-09T03:50:42Z', exit_at: '2026-11-23T03:50:15.8Z' }];
  const row = { status: 'FILLED', symbol: 'Z', strategy: 'rotation', side: 'SELL', at: '2026-11-23T03:50:15Z' };
  assert.equal(tradeFor(row, trades), 't');
  assert.equal(tradeFor({ ...row, side: 'BUY', at: '2026-11-09T03:50:40Z' }, trades), 't');
  assert.equal(tradeFor({ ...row, status: 'REFUSED' }, trades), null);
  assert.equal(tradeFor({ ...row, strategy: 'chat' }, trades), null);
});

test('tradeFor links a SELL via exit_at and a BUY via entry_at; Today feeds it the paper trade list', async () => {
  const closed = { id: 'c', symbol: 'Q', strategy: 'rotation', side: 'BUY', entry_at: '2026-12-01T04:00:00Z', exit_at: '2026-12-07T04:00:00Z' };
  assert.equal(tradeFor({ status: 'FILLED', symbol: 'Q', strategy: 'rotation', side: 'SELL', at: '2026-12-07T04:00:30Z' }, [closed]), 'c');
  assert.equal(tradeFor({ status: 'FILLED', symbol: 'Q', strategy: 'rotation', side: 'BUY', at: '2026-12-01T04:00:30Z' }, [closed]), 'c');
  const src = (await import('node:fs')).readFileSync(new URL('../components/ai/Today.jsx', import.meta.url), 'utf8');
  assert.match(src, /endpoints\.trades\(\{ venue: 'paper'/);
  assert.match(src, /trades=\{list\}/);
});
