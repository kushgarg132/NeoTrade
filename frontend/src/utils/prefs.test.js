import { test } from 'node:test';
import assert from 'node:assert/strict';

const m = {};
globalThis.localStorage = { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = v; } };
const { getPref, setPref } = await import('./prefs.js');

test('prefs round-trip, fallback, corrupt', () => {
  assert.equal(getPref('nt_range', '1Y'), '1Y');
  setPref('nt_range', '6M');
  assert.equal(getPref('nt_range', '1Y'), '6M');
  m.nt_delta = '{oops';
  assert.equal(getPref('nt_delta', 'inr'), 'inr');
});
