import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shouldClose } from './sheetDrag.js';

test('shouldClose', () => {
  assert.equal(shouldClose({ dy: 200, height: 600, ms: 400 }), true);
  assert.equal(shouldClose({ dy: 100, height: 600, ms: 400 }), false);
  assert.equal(shouldClose({ dy: 60, height: 600, ms: 80 }), true);
  assert.equal(shouldClose({ dy: -50, height: 600, ms: 50 }), false);
});
