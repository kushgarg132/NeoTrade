import { test } from 'node:test';
import assert from 'node:assert/strict';
import { matchPages } from './pages.js';

test('matchPages', () => {
  const g = matchPages('guard', false);
  assert.equal(g.length, 1);
  assert.equal(g[0].path, '/settings/guardrails');
  assert.deepEqual(matchPages('lab', false), []);
  assert.ok(matchPages('lab', true).some((p) => p.path === '/settings/lab'));
  assert.deepEqual(matchPages('', true), []);
});
