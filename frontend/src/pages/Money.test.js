import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// Source-contract pins for the Money redesign (no DOM runner in this repo).
const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');
const page = read('./Money.jsx');
const holdings = read('../components/money/HoldingsTab.jsx');
const overview = read('../components/money/OverviewTab.jsx');
const chart = read('../components/money/ValueChart.jsx');

test('empty account offers both Connect your broker and Import files in one Empty', () => {
  const empty = page.split('<Empty')[1].split('/>')[0];
  assert.match(empty, /Connect your broker/);
  assert.match(empty, /Import files/);
  assert.match(empty, /\/settings\/brokers/);
});

test('holdings with no rows also offers both actions', () => {
  assert.match(holdings, /Connect your broker/);
});

test('stale holdings show a warning badge above the figure', () => {
  const stale = page.indexOf('holdingsStale(');
  assert.ok(stale > 0 && stale < page.indexOf('Total gain'));
  assert.match(page, /Badge kind="unproven"/);
});

test('page says these are your own broker figures', () => {
  assert.match(page, /Your account/);
});

test('headline carries total P&L, private', () => {
  assert.match(page, /Total gain/);
  assert.match(page, /private[^\n]*h\.pnl/);
});

test('holdings rows: value, quantity at price, weight, private P&L and today, then verdict and why; an allocation strip', () => {
  assert.match(holdings, /h\.last_price/);
  assert.match(holdings, /<Move value=\{dayRupees\(h\)\} frac=\{dayFraction\(h\)\}/); // today and total both on the row
  assert.match(holdings, /<Move value=\{h\.pnl\}/);
  assert.match(holdings, /className="private">\{inr\(value, \{ sign: true \}\)\}/);
  assert.doesNotMatch(holdings, /MoreHorizontal/);
  assert.match(holdings, /MARKET_WHY/);
  assert.doesNotMatch(holdings, /min-h-16/);
  assert.doesNotMatch(holdings, /border-l-\[3px\]/); // no coloured side stripes
  assert.match(holdings, /<Allocation rows=\{all\} \/>/);
});

test('overview does not stack empties when there is no headline, and drops the duplicate P&L card', () => {
  assert.match(overview, /if \(!headline\) return null/);
  assert.doesNotMatch(overview, /label="Put in"/);
});

test('value chart uses chartTheme', () => {
  assert.match(chart, /chartTheme/);
});

test('a failed holdings load shows ErrorLine + Retry, not the empty state', () => {
  const hook = read('../components/money/useHoldings.js');
  assert.match(hook, /error: error && !snapshot/);
  assert.match(hook, /status !== 404/);
  assert.match(holdings, /error \? \(\s*<ErrorLine[^>]*onRetry/);
  assert.match(overview, /error \? \(\s*<ErrorLine[^>]*onRetry/);
});

test('holdings rows never truncate the ticker or the verdict', () => {
  assert.doesNotMatch(holdings, /font-semibold text-\[var\(--text\)\] truncate/);
  assert.match(holdings, /\{h\.verdict && <span[^\n]*><VerdictPill v=\{h\.verdict\} \/><\/span>\}/);
  assert.doesNotMatch(holdings, /VerdictPill[^\n]*truncate/);
});

test('headline is a Hero with a today chip, no Today Stat', () => {
  assert.match(page, /import Hero from/);
  assert.match(page, /import DeltaChip from/);
  assert.match(page, /<Hero[^>]*label="Your account"/);
  assert.match(page, /suffix="today"/);
  assert.doesNotMatch(page, /label="Today"/);
  assert.match(page, /NIFTY XIRR/);
  assert.match(page, /<span className="private">\{inr\(h\.value - h\.pnl\)\}/);
});

test('Connect link text sits on the accent fill via --accent-ink', () => {
  assert.match(page, /text-\[var\(--accent-ink\)\]/);
  assert.doesNotMatch(page, /text-\[var\(--surface\)\]/);
});

test('overview: the AI review folded first, then chart, what drove it, the mix and movers', () => {
  const at = ['<WhyMoved', '<ValueChart', '<Drivers', '<Mix', 'Biggest movers today'].map((x) => overview.indexOf(x, overview.indexOf('const OverviewTab')));
  assert.ok(at.every((i) => i > 0), at.join());
  assert.deepEqual([...at].sort((a, b) => a - b), at);
  assert.match(overview, /driverRows\(drivers\?\.\[period\]\)/);
  assert.match(overview, /Read the full review/);
});
