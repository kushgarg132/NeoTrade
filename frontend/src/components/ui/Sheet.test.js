import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = readFileSync(new URL('./Sheet.jsx', import.meta.url), 'utf8');

test('Sheet is a native modal dialog', () => {
  assert.match(src, /showModal\(\)/);
  assert.match(src, /className=.*sheet/);
  assert.match(src, /'cancel'/);
  assert.doesNotMatch(src, /fixed inset-0/);
});

test('Sheet has a labelled close button', () => {
  assert.match(src, /aria-label="Close"/);
});
