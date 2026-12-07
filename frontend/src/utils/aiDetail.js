/** Pure helpers for the AI strategy and trade pages. */
import { MIN_N } from './forward.js';

/** The scorecard row for one strategy, or null when it has no trades yet. */
export const strategyRow = (card, name) => (card?.strategies || []).find((s) => s.strategy === name) || null;

/** Parked wins, then paused (autopilot.paused names), then the forward proven badge. */
export const strategyStatus = ({ row, badge, paused, name }) => {
  if (row?.parked) return { label: 'Parked', tone: 'neutral' };
  if (name && (paused || []).includes(name)) return { label: 'Paused', tone: 'loss' };
  return badge?.tone === 'success' ? { label: 'Proven', tone: 'success' } : { label: 'Unproven', tone: 'neutral' };
};

const heldFor = (from, to) => {
  if (!from) return '–';
  const mins = Math.max(0, Math.round(((to ? new Date(to) : new Date()) - new Date(from)) / 60000));
  if (mins < 60) return `${mins}m`;
  if (mins < 1440) return `${Math.floor(mins / 60)}h ${mins % 60}m`;
  return `${Math.floor(mins / 1440)}d`;
};

/** net = realized - costs only once closed; an open trade has no net yet. */
export const tradeSummary = (t) => {
  const open = t?.status === 'OPEN';
  const costs = t?.costs || 0;
  const gross = open ? null : t?.realized_pnl ?? 0;
  const net = open ? null : gross - costs;
  const cost = (t?.entry_price || 0) * (t?.quantity || 0);
  const move = typeof t?.mark === 'number' && t.entry_price ? ((t.mark - t.entry_price) / t.entry_price) * (t.side === 'SELL' ? -1 : 1) : null;
  const unrealized = t?.unrealized ?? null;
  const ret = open ? (unrealized != null && cost ? unrealized / cost : move) : cost ? net / cost : null;
  return { open, gross, costs, net, ret, unrealized, held: heldFor(t?.entry_at, t?.exit_at) };
};

/** symbol -> id of its open trade, from GET /trading/trades?status=OPEN. A symbol with none is absent (callers fall back to the stock). */
// A symbol with two open trades (two strategies or modes) maps to none: the row links to the stock instead.
export const openTradeIds = (trades) => {
  const by = {};
  (trades || []).filter((t) => t.status === 'OPEN' && t.id != null).forEach((t) => { by[t.symbol] = t.symbol in by ? null : t.id; });
  return by;
};

/** symbol -> { id, strategy } of its open trade; a symbol with two or more open trades is absent. */
export const openTrades = (trades) => {
  const by = {};
  (trades || []).filter((t) => t.status === 'OPEN' && t.id != null).forEach((t) => { by[t.symbol] = t.symbol in by ? null : { id: t.id, strategy: t.strategy, ...(t.context && { context: t.context }) }; });
  return Object.fromEntries(Object.entries(by).filter(([, v]) => v));
};

// Codes the engine emits (backend/strategies/longterm/analyst_verdict.py); factor and Picks trades carry only their strategy name.
const REASON_TEXT = {
  analyst_bullish_verdict: "The AI analyst's verdict on this stock turned bullish.",
  analyst_verdict: "The AI analyst's verdict on this stock turned bullish.",
  factor_momentum_lowvol: 'Held for strong momentum and low volatility in the scheduled rebalance.',
};

/** A reason code as one plain sentence; an unknown code comes back as is. */
export const reasonText = (code, context = {}) => {
  if (code === 'rotation_top_rank') {
    const n = /W(\d+)/.exec(context.week || '')?.[1];
    return n ? `Ranked near the top on momentum for week ${Number(n)}` : 'Ranked near the top on momentum';
  }
  if (String(code).startsWith('picks:')) return 'A Picks setup had its entry conditions line up.';
  return REASON_TEXT[code] || code;
};

/** "12.5% of the book", null when there is no weight. */
export const weightText = (weight) => (weight == null ? null : `${+(weight * 100).toFixed(1)}% of the book`);

/** One line on whether a strategy has earned trust. */
export const verdictLine = ({ status, n } = {}) => {
  if (status === 'Parked') return 'Parked';
  if (status === 'Paused') return 'Paused: losing over 30+ trades';
  if (status === 'Proven') return `Proven on ${n} trades`;
  if (n == null) return 'Unproven';
  return `Unproven · ${n} of ${MIN_N} trades scored · needs ${MIN_N - n} more`;
};

/** Closed trades by exit time as a running net (realized - costs): [{ date (IST), net }]. */
export const equityPoints = (trades) => {
  let net = 0;
  return (trades || []).filter((t) => t.status === 'CLOSED')
    .sort((a, b) => String(a.exit_at).localeCompare(String(b.exit_at)))
    .map((t) => {
      net += (t.realized_pnl ?? 0) - (t.costs ?? 0);
      return { date: new Date(t.exit_at).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }), net: Math.round(net * 100) / 100 };
    });
};

/** The n open positions that moved most against their cost, either way. positions: object or array. */
export const movers = (positions, n = 3) => {
  const move = (p) => Math.abs((p.unrealized_pnl ?? 0) / ((p.quantity || 1) * (p.avg_price || 1)));
  return Object.values(positions || {}).filter((p) => p.quantity).sort((a, b) => move(b) - move(a)).slice(0, n);
};

/** Old tab names keep working: scoreboard -> record, positions -> holdings, activity -> today. */
export const aiTab = (raw) => ({ scoreboard: 'record', positions: 'holdings', activity: 'today' }[raw] || raw);

/** AI -> Positions -> Closed: closed trades newest first, each with its net P&L (after charges) and return on
 *  cost, plus the totals. */
export const closedTrades = (trades = []) => {
  const rows = trades
    .filter((t) => t.status === 'CLOSED')
    .map((t) => {
      const net = t.net_pnl ?? (t.realized_pnl ?? 0) - (t.costs ?? 0);
      const cost = (t.quantity || 0) * (t.entry_price || 0);
      return { ...t, net, ret: cost ? net / cost : null };
    })
    .sort((a, b) => String(b.exit_at).localeCompare(String(a.exit_at)));
  return { rows, total: rows.reduce((s, t) => s + t.net, 0), wins: rows.filter((t) => t.net > 0).length };
};
