import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dayMonth, formatClock, marketPhase } from './formatters.js';

// NSE in IST: pre-open 09:00-09:15, open 09:15-15:30, weekdays except NSE holidays; everything else is closed.
test('market phase follows the NSE session, not just the clock before the open', () => {
  assert.equal(marketPhase(new Date('2026-10-06T18:37:00Z')), 'closed'); // Wed 00:07 IST
  assert.equal(marketPhase(new Date('2026-10-07T03:35:00Z')), 'pre'); // Wed 09:05 IST
  assert.equal(marketPhase(new Date('2026-10-07T04:00:00Z')), 'open'); // Wed 09:30 IST
  assert.equal(marketPhase(new Date('2026-10-07T10:05:00Z')), 'closed'); // Wed 15:35 IST
  assert.equal(marketPhase(new Date('2026-10-04T04:00:00Z')), 'closed'); // Sunday
  assert.equal(marketPhase(new Date('2026-10-20T04:00:00Z')), 'closed'); // Tue 09:30 IST, NSE holiday
  assert.equal(marketPhase(new Date('2026-10-19T18:35:00Z')), 'closed'); // Tue 00:05 IST (still Mon in UTC)
});

test('formatClock: 12-hour IST', () => {
  assert.equal(formatClock('2026-10-07T09:50:00Z'), '3:20 PM');
  assert.equal(formatClock('2026-10-07T03:45:00Z'), '9:15 AM');
  assert.equal(formatClock('2026-10-06T18:30:00Z'), '12:00 AM');
  assert.equal(formatClock(null), '—');
});

test('asOf: clock in session, stale past 15 min; closed says last close, dated after a long weekend', async () => {
  const { asOf } = await import('./formatters.js');
  const now = Date.parse('2026-10-23T09:00:00Z'); // Fri 14:30 IST
  assert.equal(asOf(null), null);
  assert.deepEqual(asOf(now / 1000 - 60, 'open', now), { text: 'as of 2:29 PM', stale: false });
  assert.deepEqual(asOf(now - 16 * 60_000, 'session', now), { text: 'Stale · as of 2:14 PM', stale: true });
  assert.deepEqual(asOf(now - 3_600_000, 'closed', now), { text: 'Market closed · last close', stale: false });
  const old = asOf(now - 5 * 86_400_000, 'post', now);
  assert.equal(old.stale, true);
  assert.match(old.text, /^Stale · as of 18 OCT 2026/);
});

test('formatSigned rounds before choosing the sign', async () => {
  const { formatSigned } = await import('./formatters.js');
  assert.equal(formatSigned(-0.001), '₹0.00');
  assert.equal(formatSigned(0.004), '₹0.00');
  assert.equal(formatSigned(-12.5), '−₹12.50');
  assert.equal(formatSigned(3), '+₹3.00');
});

test('dayMonth: an ISO date or timestamp as "14 Dec" in IST', () => {
  assert.equal(dayMonth('2026-12-14'), '14 Dec');
  assert.equal(dayMonth('2026-12-07T19:00:00Z'), '8 Dec');
});
