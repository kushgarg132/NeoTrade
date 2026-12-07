import { inr, pct, tone } from '../components/ui/format.js';

/**
 * The AI scoreboard from GET /today `scoreboard.month` ({mine, ai}) and
 * GET /analytics/scorecard (paper). Either may be missing; its figures show "—".
 * Percent fields in the scorecard are already percents (12.5 = 12.5%).
 */
export const scoreboard = ({ month, card, capital, mineValue } = {}) => {
  const t = card?.totals;
  const p = (v, sign) => (v == null ? '—' : pct(v / 100, { sign, dp: 1 }));
  // % of the capital each book works with, so AI, You and NIFTY read in one unit.
  const share = (v, base) => (v == null || !base ? '—' : pct(v / base, { sign: true, dp: 1 }));
  return {
    versus: [
      // `pct` is the same figure in percent (null when missing), for the bars on one scale.
      { label: 'AI', value: share(month?.ai, capital), tone: tone(month?.ai), pct: month?.ai == null || !capital ? null : (month.ai / capital) * 100 },
      { label: 'You', value: share(month?.mine, mineValue), tone: tone(month?.mine), pct: month?.mine == null || !mineValue ? null : (month.mine / mineValue) * 100 },
      { label: 'NIFTY', value: p(card?.nifty_return_pct, true), tone: tone(card?.nifty_return_pct), pct: card?.nifty_return_pct ?? null },
    ],
    niftyFrom: card?.totals?.first_day || null,
    stats: [
      { label: 'Win rate', value: t ? pct(t.win_rate, { dp: 0 }) : '—' },
      { label: 'Trades', value: t ? String(t.trades) : '—' },
      { label: 'Charges', value: t ? inr(t.costs) : '—' },
      { label: 'Max drawdown (peak to trough)', value: t ? p(t.max_drawdown_pct) : '—', tone: t?.max_drawdown > 0 ? 'loss' : 'neutral' },
      // The bar to clear: the AI's result minus the same rupees held in NIFTY over each trade's own days.
      { label: 'vs same money in NIFTY', value: t?.vs_nifty == null ? '—' : inr(t.vs_nifty, { sign: true }), tone: tone(t?.vs_nifty) },
    ],
  };
};

/**
 * The AI book as the AI page header shows it, from GET /today `autopilot`, GET /analytics/pnl (paper)
 * and its scorecard: current value, today's P&L and that as a fraction of capital. Missing parts are null.
 */
export const aiBook = ({ autopilot, pnl, card } = {}) => {
  const t = pnl?.today;
  const day = t ? (t.net ?? t.realized ?? 0) + (t.day_move ?? t.unrealized ?? 0) : null; // day_move: today's move on open positions, not their gain since entry
  const value = autopilot?.capital != null && card?.totals ? autopilot.capital + (card.totals.net || 0) + (t?.unrealized || 0) : null;
  const dayPct = day != null && autopilot?.capital ? day / autopilot.capital : null;
  // Since the AI began: closed trades' net plus open positions at mark.
  const total = value != null ? value - autopilot.capital : null;
  const totalPct = total != null && autopilot.capital ? total / autopilot.capital : null;
  return { value, day, dayPct, total, totalPct };
};
