// Strategy names and one-line descriptions, for the AI account's trades (old engine trades keep their names).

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

/** One plain sentence on what a strategy does: the table, then any Picks setup. */
export const strategyAbout = (name) =>
  STRATEGY_ABOUT[name] || (String(name).startsWith('picks:') ? STRATEGY_ABOUT['picks:'] : null);
