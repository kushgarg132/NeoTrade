import { test } from 'node:test';
import assert from 'node:assert/strict';
import { navFor } from './navDirection.js';

test('navFor', () => {
  assert.equal(navFor('/', '/money'), 'tab');
  assert.equal(navFor('/money', '/stock/X'), 'push');
  assert.equal(navFor('/stock/X', '/money'), 'back');
  assert.equal(navFor('/ai/strategy/r', '/ai/trade/1'), 'push');
  assert.equal(navFor('/money?tab=tax', '/money'), 'tab');
});
