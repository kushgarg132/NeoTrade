import test from 'node:test';
import assert from 'node:assert/strict';
import { tileHeadlines, briefKind, showWeekly, alerts, newsWhy, changeRows, sinceWord } from './home.js';

test('newsWhy names the headline, else the market, else no news', () => {
  assert.equal(newsWhy({ cause: { title: 'Q2 miss' }, vs_nifty: -6 }), 'Q2 miss');
  assert.equal(newsWhy({ cause: null, vs_nifty: 0.4 }), 'Moved with the market');
  assert.equal(newsWhy({ cause: null, vs_nifty: -3.5 }), 'No news found');
  assert.equal(newsWhy({ cause: null, vs_nifty: null }), 'No news found');
});

test('missing data gives dashes, never throws', () => {
  const t = tileHeadlines(null, null, null);
  assert.equal(t.money.value, '—');
  assert.equal(t.ideas.value, '—');
  assert.equal(t.ai.value, '—');
  assert.equal(t.market.value, '—');
});

test('full data', () => {
  const t = tileHeadlines(
    { backdrop: { regime: { label: 'risk_on' } } },
    { headline: { value: 409205, day_change: 3000, day_change_pct: 0.74, xirr: 0.142 } },
    [{ name: 'NIFTY 50', percent: -0.4 }],
    { count: 4, actions: [{ kind: 'bad_news' }, { kind: 'stop_hit' }, { kind: 'idea' }], ideas: [{}, {}] },
    { value: 1050000, day: 1200, dayPct: 0.0012 },
  );
  assert.equal(t.money.value, '₹4,09,205');
  assert.equal(t.money.sub, 'today +0.74%');
  assert.equal(t.ideas.value, '4');
  assert.equal(t.ideas.sub, '2 to review · 2 ideas');
  assert.equal(t.ai.value, '₹10,50,000');
  assert.equal(t.ai.sub, 'today +₹1,200 (+0.12%)');
  assert.equal(t.market.value, '-0.40%');
  assert.equal(t.market.tone, 'loss');
});

test('partial: pulse without overview, regime without index', () => {
  const t = tileHeadlines({ pulse: { value: 1000, day_change: 0, day_change_pct: 0 }, backdrop: { regime: { label: 'neutral' } } }, null, []);
  assert.equal(t.money.sub, 'today 0.00%');
  assert.equal(t.market.value, 'Neutral');
});

test('a non-array indices response does not crash', () => {
  assert.equal(tileHeadlines({}, null, { error: 'x' }).market.value, '—');
});

test('brief kind and weekly day', () => {
  assert.equal(briefKind('pre'), 'premarket');
  assert.equal(briefKind('post'), 'postclose');
  assert.equal(briefKind('session'), null);
  assert.equal(showWeekly(new Date('2026-10-18T06:00:00Z')), true); // Sunday
  assert.equal(showWeekly(new Date('2026-10-21T06:00:00Z')), false);
});

test('alerts only when something needs attention', () => {
  assert.deepEqual(alerts(null), []);
  assert.deepEqual(alerts({ accounts: { mine: { broker: 'kite', state: 'ACTIVE' } }, live_armed: { autopilot: false, strategies: [] }, kill_switch: { tripped: false } }), []);
  const a = alerts({ accounts: { mine: { broker: 'kite', state: 'EXPIRED' } }, live_armed: { autopilot: true, strategies: ['x'] }, kill_switch: { tripped: true }, ai_stopped: true });
  assert.deepEqual(a.map((x) => x.id), ['kill', 'ai-loss', 'live', 'login-mine']); // most severe first
  assert.equal(a[1].to, '/ai');
  assert.deepEqual(a.map((x) => !!x.danger), [true, false, false, false]); // only the kill switch is red
});

test('outside the session the day change is the last session, and tiles carry freshness', () => {
  const now = Date.parse('2026-10-24T06:00:00Z'); // Saturday
  const t = tileHeadlines(
    { phase: 'closed' },
    { headline: { value: 1000, day_change: 10, day_change_pct: 1, as_of: '2026-10-24T05:59:00Z' } },
    [{ name: 'NIFTY 50', percent: 0.5, at: now / 1000 - 600 }],
    null, null, now,
  );
  assert.equal(t.money.sub, 'last session +1.00%');
  assert.equal(t.money.meta.text, 'Market closed · last close');
  assert.equal(t.market.meta.text, 'Market closed · last close');
  assert.equal(tileHeadlines({ phase: 'session' }, null, [{ name: 'NIFTY 50', percent: 0.5 }]).market.meta, null);
});

test('an expired login alert names its broker so the tap can open that broker login', () => {
  const [up, ai] = alerts({ accounts: { mine: { broker: 'upstox', state: 'EXPIRED' }, ai: { broker: 'kite', state: 'EXPIRED' } } });
  assert.equal(up.login, 'upstox');
  assert.equal(ai.login, 'kite');
  assert.equal(up.to, '/settings/brokers'); // the fallback when the login URL cannot be built
});

import { vsNifty, nextOpenLabel } from './home.js';

test('vsNifty says the gap in points and words', () => {
  assert.deepEqual(vsNifty(-1.47, 1.05), { gap: -2.52, text: '2.5 pts behind NIFTY' });
  assert.equal(vsNifty(2, 1).text, '1.0 pts ahead of NIFTY');
  assert.equal(vsNifty(1.02, 1).text, 'level with NIFTY');
  assert.equal(vsNifty(null, 1), null);
});

test('nextOpenLabel reads the IST weekday and time', () => {
  assert.equal(nextOpenLabel('2026-11-02T09:15:00+05:30'), 'opens Mon 09:15');
  assert.equal(nextOpenLabel(null), null);
});

import { briefLines } from './home.js';

test('the digest brief drops its account line: the hero already says it', () => {
  const text = 'After the close\nYour account: ₹390,135, today −₹5,818 (-1.5%)\nWhat moved your money:\n• CPPLUS -3.5% — no news found';
  assert.ok(!briefLines(text, null).lines.some((l) => l.startsWith('Your account:')));
  assert.ok(briefLines(text, null).lines.includes('What moved your money:'));
});

test('changeRows: nothing new means no card, even when the value moved', () => {
  assert.deepEqual(changeRows(null, { day_change: 10 }, 'post'), []);
  assert.deepEqual(changeRows({ ai_trades: [], plan: { risk_off: false, buys: [], sells: [] }, alerts: { count: 0 } }, { day_change: 10 }, 'post'), []);
});

test('changeRows: value first, then trades, plan and alerts', () => {
  const rows = changeRows({
    ai_trades: [{ symbol: 'INFY.NS', side: 'BUY', mode: 'paper' }, { symbol: 'TCS', side: 'SELL', mode: 'paper' }],
    plan: { risk_off: false, buys: ['TRENT'], sells: ['SBIN', 'ITC'] },
    alerts: { count: 1, latest: 'Stop hit' },
  }, { day_change: -500 }, 'session');
  assert.deepEqual(rows.map((r) => r.id), ['value', 'trades', 'plan', 'alerts']);
  assert.equal(rows[0].sub, 'Today');
  assert.equal(rows[0].rightTone, 'loss');
  assert.equal(rows[1].title, '2 AI trades');
  assert.equal(rows[1].sub, 'Paper: bought INFY, sold TCS');
  assert.equal(rows[2].sub, 'Buy TRENT, sell SBIN, ITC');
  assert.equal(rows[3].title, '1 alert sent');
});

test('changeRows: risk-off, a live trade and no value', () => {
  const rows = changeRows({ ai_trades: [{ symbol: 'INFY', side: 'SELL', mode: null }], plan: { risk_off: true, buys: [], sells: ['SBIN'] }, alerts: { count: 0 } }, null, 'post');
  assert.deepEqual(rows.map((r) => r.id), ['trades', 'plan']);
  assert.equal(rows[0].sub, 'Sold INFY');
  assert.equal(rows[1].sub, 'Risk-off: no new buys');
});

test('sinceWord: yesterday in IST, else the weekday', () => {
  const tue = Date.parse('2026-11-03T10:00:00+05:30');
  assert.equal(sinceWord('2026-11-02', tue), 'yesterday');
  assert.equal(sinceWord('2026-10-30', Date.parse('2026-11-02T10:00:00+05:30')), 'Friday');
  assert.equal(sinceWord('2026-11-02', Date.parse('2026-11-03T00:30:00+05:30')), 'yesterday');
});
