import { test } from 'node:test';
import assert from 'node:assert/strict';
import { withTimeout } from './useLoad.js';

test('withTimeout rejects a hung promise', async () => {
  await assert.rejects(withTimeout(new Promise(() => {}), 10), { message: 'timeout' });
});
test('withTimeout passes a value through', async () => {
  assert.equal(await withTimeout(Promise.resolve(1), 10), 1);
});
