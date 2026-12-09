import { test, mock, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { notify, dismiss, subscribe, list, saveFailed } from './notify.js';

beforeEach(() => { list().slice().forEach((t) => dismiss(t.id)); });

test('notify adds one item that subscribers see', () => {
  let seen = [];
  const off = subscribe((l) => { seen = l; });
  notify('a');
  off();
  assert.equal(seen.length, 1);
  assert.equal(seen[0].text, 'a');
  assert.equal(seen[0].tone, 'neutral');
});

test('a fourth notify drops the first', () => {
  ['1', '2', '3', '4'].forEach((t) => notify(t));
  assert.deepEqual(list().map((t) => t.text), ['2', '3', '4']);
});

test('dismiss removes it', () => {
  const id = notify('x');
  dismiss(id);
  assert.equal(list().length, 0);
});

test('saveFailed text and tone', () => {
  saveFailed('your watchlist');
  assert.equal(list()[0].text, "Couldn't save your watchlist. Try again.");
  assert.equal(list()[0].tone, 'loss');
});

test('auto-dismisses after 4000 ms', () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  notify('t');
  mock.timers.tick(3999);
  assert.equal(list().length, 1);
  mock.timers.tick(1);
  assert.equal(list().length, 0);
  mock.timers.reset();
});
