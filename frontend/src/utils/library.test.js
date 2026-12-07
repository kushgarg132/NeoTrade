import { test } from 'node:test';
import assert from 'node:assert/strict';
import { recordLine, statusOf, strategyAbout, STRATEGY_ABOUT } from './library.js';

const card = (over = {}) => ({
  backtest: { passed: true }, paper: { passed: true }, learned: { paused: false }, stats: { all: null }, ...over,
});

test('status from gates and learning', () => {
  assert.equal(statusOf(card()), 'live-ready');
  assert.equal(statusOf(card({ paper: { passed: false } })), 'paper');
  assert.equal(statusOf(card({ backtest: null })), 'untested');
  assert.equal(statusOf(card({ learned: { paused: true } })), 'paused');
});

test('record line', () => {
  assert.equal(recordLine(card()), 'No paper trades yet');
  assert.equal(recordLine(card({ stats: { all: { trades: 12, win_rate: 0.583, net: 3200 } } })),
    '12 trades · win 58% · net ₹+3,200');
  assert.equal(recordLine(card({ stats: { all: { trades: 1, win_rate: 0, net: -45.6 } } })),
    '1 trade · win 0% · net ₹−46');
});

test('strategy codes read as names', async () => {
  const { strategyName } = await import('./library.js');
  assert.equal(strategyName('orb_breakout'), 'Opening-range breakout');
  assert.equal(strategyName('oversold_rsi_below_lower_band'), 'Oversold rsi below lower band');
  assert.equal(strategyName(undefined), undefined);
});

test('strategyName spaces a family prefix', async () => {
  const { strategyName } = await import('./library.js');
  assert.equal(strategyName('picks:pullback'), 'Picks: pullback');
  assert.equal(strategyName('orb_breakout'), 'Opening-range breakout');
});

test('strategyAbout: card description, then the table, then picks:, else null', () => {
  assert.equal(strategyAbout('built:x', { built: { description: 'Mine' } }), 'Mine');
  assert.match(strategyAbout('picks:pullback'), /Picks setup/);
  assert.match(strategyAbout('rotation'), /momentum/);
  assert.equal(strategyAbout('nope'), null);
  for (const k of ['orb_breakout', 'orb_options', 'gap_and_go', 'gap_fill_fade', 'relative_strength_sector', 'vwap_reversion', 'rsi_momentum_scalp', 'macd_crossover', 'trend_day_pullback', 'cash_secured_put', 'chat', 'analyst_verdict', 'factor_momentum_lowvol']) assert.ok(STRATEGY_ABOUT[k], k);
});
