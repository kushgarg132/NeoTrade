// The strategy library (GET /strategies/library), for the Library page.

/** 'paused' | 'untested' | 'live-ready' | 'paper' -- where a strategy stands for this account. */
export const statusOf = (card) => {
  if (card?.learned?.paused) return 'paused';
  if (!card?.backtest) return 'untested';
  return card.backtest.passed && card.paper?.passed ? 'live-ready' : 'paper';
};

const rupees = (value) => {
  const n = Math.round(value || 0);
  return `₹${n < 0 ? '−' : '+'}${Math.abs(n).toLocaleString('en-IN')}`;
};

/** "12 trades · win 58% · net ₹+3,200", or "No paper trades yet". */
export const recordLine = (card) => {
  const all = card?.stats?.all;
  if (!all || !all.trades) return 'No paper trades yet';
  return `${all.trades} trade${all.trades === 1 ? '' : 's'} · win ${Math.round((all.win_rate || 0) * 100)}% · net ${rupees(all.net)}`;
};

const STRATEGY_NAMES = {
  orb_breakout: 'Opening-range breakout',
  orb_options: 'Opening-range options',
  gap_and_go: 'Gap and go',
  gap_fill_fade: 'Gap-fill fade',
  relative_strength_sector: 'Sector strength',
  vwap_reversion: 'VWAP reversion',
  rsi_momentum_scalp: 'RSI momentum scalp',
  macd_crossover: 'MACD crossover',
  trend_day_pullback: 'Trend-day pullback',
  cash_secured_put: 'Cash-secured put',
};

/** "Year: PF 1.4, 52 trades · Last 90 days ₹+3,200"; a swing row reads "3 years" / "Last 180 days" and adds the buy-and-hold test. */
export const builtLine = (metrics, horizon) => {
  const { year, holdout, benchmark } = metrics || {};
  if (!year || !holdout) return '';
  const swing = horizon === 'swing';
  const pct = (n) => `${n >= 0 ? '+' : ''}${n.toFixed(1)}%`;
  const bench = benchmark ? ` · vs buy-and-hold ${pct(benchmark.strategy_pct)} / ${pct(benchmark.buy_hold_pct)}` : '';
  return `${swing ? '3 years' : 'Year'}: PF ${year.pf}, ${year.trades} trades · ${swing ? 'Last 180 days' : 'Last 90 days'} ${rupees(holdout.net)}${bench}`;
};

/** A strategy or rule code as a trader reads it: "orb_breakout" -> "Opening-range breakout". */
export const strategyName = (code) =>
  code ? STRATEGY_NAMES[code] || `${code.charAt(0).toUpperCase()}${code.slice(1).replace(/_/g, ' ').replace(/:/g, ': ')}` : code;

export const STRATEGY_ABOUT = {
  rotation: 'Each week, holds the strongest stocks by momentum and sells any that drop out of the top ranks.',
  factor_momentum_lowvol: 'Buys stocks with strong momentum and low volatility, and rebalances them on a schedule.',
  analyst_verdict: "Trades the AI analyst's buy verdicts on a stock, sized by the rules.",
  'picks:': "Trades a Picks setup: entries when the setup's conditions line up.",
  chat: 'Trades you placed by asking the AI in chat.',
  orb_breakout: 'Buys when price breaks out of the first 15-minute range of the day.',
  orb_options: 'Buys a call or put option when price breaks out of the opening range.',
  gap_and_go: 'Follows a stock that gaps up at the open and keeps going.',
  gap_fill_fade: 'Trades against an opening gap, betting price returns to the previous close.',
  relative_strength_sector: 'Buys stocks that are stronger than their sector, and sells the weaker ones.',
  vwap_reversion: "Trades price back toward the day's VWAP after it stretches away.",
  rsi_momentum_scalp: 'Takes quick trades when RSI shows momentum building.',
  macd_crossover: 'Buys when the MACD line crosses above its signal line.',
  trend_day_pullback: 'On a trending day, buys a shallow pullback in the direction of the trend.',
  cash_secured_put: 'Sells a put option on a stock you would be happy to own, with the cash set aside.',
};

/** One plain sentence on what a strategy does: its own description, then the table, then any Picks setup. */
export const strategyAbout = (name, card) =>
  card?.built?.description || STRATEGY_ABOUT[name] || (String(name).startsWith('picks:') ? STRATEGY_ABOUT['picks:'] : null);
