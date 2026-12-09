import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

// Source-contract pins for the final-review fix wave (no DOM runner here).
const rd = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');

test('router is a data router so viewTransition runs', () => {
  const s = rd('./main.jsx');
  assert.match(s, /createBrowserRouter/);
  assert.match(s, /<RouterProvider/);
  assert.doesNotMatch(s, /<BrowserRouter/);
  // A descendant <Routes> navigates without the data router and drops viewTransition.
  assert.match(s, /createRoutesFromElements\(/);
  assert.match(s, /\{appRoutes\}/);
  assert.doesNotMatch(rd('./App.jsx'), /<Routes>/);
  assert.match(rd('./App.jsx'), /<Outlet \/>/);
});

test('DeltaChip toggle sits beside the row link and keeps its figure audible', () => {
  const chip = rd('./components/ui/DeltaChip.jsx');
  assert.doesNotMatch(chip, /aria-label/);
  assert.match(chip, /aria-pressed/);
  assert.match(rd('./components/ui/ListRow.jsx'), /aside/);
  for (const f of ['./components/ai/HoldingRow.jsx', './components/money/HoldingsTab.jsx']) {
    const s = rd(f);
    assert.match(s, /aside=/);
    assert.doesNotMatch(s, /preventDefault/);
  }
});

test('ValueChart clamps the shared nt_range pref to /mine/history ranges', () => {
  assert.match(rd('./components/money/ValueChart.jsx'), /RANGES\.includes\(stored\)/);
});

test('useLoad: slow fires after a loader swap; failure keeps last data', () => {
  const s = rd('./utils/useLoad.js');
  assert.match(s, /p\.fn !== fn \? \{ fn, data: null, error: false, loading: true, slow: true \}/);
  assert.match(s, /data: p\.fn === fn \? p\.data : null/);
});

test('Ai.jsx shows the error line only when there is no data', () => {
  assert.match(rd('./pages/Ai.jsx'), /today\.error && !today\.data\) \|\| \(pnl\.error && !pnl\.data/);
});

test('search:open reaches the phone search (404 button, shortcut, Header)', () => {
  assert.match(rd('./App.jsx'), /dispatchEvent\(new Event\('search:open'\)\)/);
  assert.match(rd('./components/dashboard/SmartSearch.jsx'), /dispatchEvent\(new Event\('search:open'\)\)/);
  const h = rd('./components/layout/Header.jsx');
  assert.match(h, /addEventListener\('search:open'/);
  assert.match(h, /setSearching\(true\)/);
});

test('Backlog optimistic revert shows saveFailed', () => {
  const s = rd('./pages/Backlog.jsx');
  assert.match(s, /saveFailed\('that change'\)/);
});

test('TradeLedger is gone', () => {
  assert.equal(existsSync(new URL('./components/dashboard/TradeLedger.jsx', import.meta.url)), false);
});
