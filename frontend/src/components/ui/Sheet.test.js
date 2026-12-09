import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = readFileSync(new URL('./Sheet.jsx', import.meta.url), 'utf8');

test('Sheet is a native modal dialog', () => {
  assert.match(src, /showModal\(\)/);
  assert.match(src, /className=.*bottom-sheet/);
  assert.doesNotMatch(src, /className=\{`sheet /); // would collide with the Tailwind `sheet` utility
  assert.match(src, /mt-auto mb-0 mx-auto sm:my-auto/); // preflight zeroes the UA dialog margin
  assert.doesNotMatch(src, /'cancel'/); // close alone: Escape fires both, onClose must run once
  assert.doesNotMatch(src, /fixed inset-0/);
});

test('Sheet has a labelled close button', () => {
  assert.match(src, /aria-label="Close"/);
});
