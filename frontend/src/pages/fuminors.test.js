import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

test('dead helpers are gone', () => {
  assert.doesNotMatch(src('../utils/useLoad.js'), /withTimeout/);
  assert.doesNotMatch(src('../utils/navDirection.js'), /navFor/);
});
test("Today's AI segment reads Home's pnl and card instead of fetching", () => {
  const row = src('../components/home/HeroRow.jsx');
  assert.doesNotMatch(row, /endpoints\./);
  assert.match(src('./Home.jsx'), /aiPnl=\{pnl\} aiCard=\{card\}/);
});
test('Home skips the duplicate first /today fetch', () => {
  assert.match(src('./Home.jsx'), /if \(!first\.current\) reloadToday\(\)/);
});
test('skeleton turns into Still loading, not both', () => {
  assert.match(src('./Ai.jsx'), /\.slow\) \? <StillLoading/);
  assert.match(src('./Money.jsx'), /slow \? <StillLoading/);
  assert.match(src('../components/money/JournalTab.jsx'), /journal\.slow \? <StillLoading/);
});
test('ImportFiles mounts only while the import sheet is open', () => {
  assert.match(src('../components/money/HoldingsTab.jsx'), /importing && <ImportFiles/);
});
test('toaster is a top-layer popover; chat panel has no lg:fade-in', () => {
  assert.match(src('../components/ui/Toaster.jsx'), /popover="manual"/);
  assert.doesNotMatch(src('../components/ChatWidget.jsx'), /lg:fade-in/);
});
test('list semantics: PlanCard rows are li, tabpanel is labelled', () => {
  assert.match(src('../components/plan/PlanCard.jsx'), /<li><ListRow/);
  assert.match(src('../components/ui/Tabs.jsx'), /aria-labelledby=\{`tab-\$\{id\}`\}/);
});
test('one feedback per failure, XIRR in words, lane note can wrap', () => {
  assert.doesNotMatch(src('../components/settings/PortfolioReview.jsx'), /window\.alert/);
  assert.match(src('./Money.jsx'), /ahead of' : 'behind'\} NIFTY/);
  assert.doesNotMatch(src('./Ideas.jsx'), /whitespace-nowrap overflow-hidden/);
});
