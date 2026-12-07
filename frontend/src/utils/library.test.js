import { test } from 'node:test';
import assert from 'node:assert/strict';
import { strategyAbout, STRATEGY_ABOUT } from './library.js';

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

test('strategyAbout: the table, then picks:, else null', () => {
  assert.match(strategyAbout('picks:pullback'), /Picks setup/);
  assert.match(strategyAbout('rotation'), /momentum/);
  assert.equal(strategyAbout('nope'), null);
  for (const k of ['orb_breakout', 'orb_options', 'gap_and_go', 'gap_fill_fade', 'relative_strength_sector', 'vwap_reversion', 'rsi_momentum_scalp', 'macd_crossover', 'trend_day_pullback', 'cash_secured_put', 'chat', 'analyst_verdict', 'factor_momentum_lowvol']) assert.ok(STRATEGY_ABOUT[k], k);
});
