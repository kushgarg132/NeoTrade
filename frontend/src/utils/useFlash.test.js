import { test } from 'node:test';
import assert from 'node:assert/strict';
import { flashFor } from './useFlash.js';

test('flashFor: gain, loss, none', () => {
  assert.equal(flashFor(null, 5), '');
  assert.equal(flashFor(5, 6), 'flash-gain');
  assert.equal(flashFor(6, 5), 'flash-loss');
  assert.equal(flashFor(5, 5), '');
});
