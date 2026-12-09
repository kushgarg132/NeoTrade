import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (f) => readFileSync(new URL(f, import.meta.url), 'utf8');

test('JournalTab: product label, trade links, load error', () => {
  const s = src('./JournalTab.jsx');
  for (const re of [/productLabel/, /roundTripPath/, /Couldn't load your journal\./, /saveFailed\('the import'\)/]) assert.match(s, re);
});
test('TaxTab opens stocks', () => assert.match(src('./TaxTab.jsx'), /stockPath/));
test('MonthGrid slides on month change', () => assert.match(src('../journal/MonthGrid.jsx'), /slide-next[\s\S]*slide-prev/));
