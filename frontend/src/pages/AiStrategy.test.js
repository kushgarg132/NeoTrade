import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const page = readFileSync(new URL('./AiStrategy.jsx', import.meta.url), 'utf8');

test('total (closed net plus open marks) is the Hero, only in the row branch', () => {
  assert.match(page, /import Hero from/);
  assert.match(page, /\) : \(\s*<Hero label="Total · paper" value=\{row\.total \?\? row\.net\}/);
  assert.equal((page.match(/<Hero /g) || []).length, 1);
  assert.doesNotMatch(page, /<Stat label="Net"/);
});

test('Hero children: Closed, Open, vs NIFTY, Win rate in a 2-col grid, 4 wide on larger screens', () => {
  const hero = page.slice(page.indexOf('<Hero'), page.indexOf('</Hero>'));
  assert.match(hero, /grid grid-cols-2[^"]*sm:grid-cols-4/);
  for (const l of ['Closed', 'Open', 'vs NIFTY', 'Win rate']) assert.match(hero, new RegExp(`<Stat label="${l}"`));
});

test('Paper record Card keeps loading, error and empty states', () => {
  assert.match(page, /<Card title="Paper record">[\s\S]*Skeleton[\s\S]*ErrorLine[\s\S]*No trades yet/);
});
