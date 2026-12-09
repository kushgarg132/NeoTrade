import React, { useEffect, useMemo, useState } from 'react';
import api, { endpoints } from '../../utils/api';
import { formatCurrency, marketPhase } from '../../utils/formatters';
import {
  RANGES, newsLean, newsMarkers, prevClose, rangeChange, toBars, tradeMarkers, visibleRanges,
} from '../../utils/stock';
import { usePref } from '../../utils/prefs.js';
import { usePrivacy } from '../../hooks/usePrivacy';
import { toneText } from '../ui/tone';
import PriceCanvas from './PriceCanvas';
import NewsStrip from './NewsStrip';
import { lean } from '../../utils/newsTrust';
import { useNewsTrust } from '../../hooks/useNewsTrust';

const INTRADAY_POLL_MS = 60_000;
const IST = 'Asia/Kolkata';

// A daily bar is a calendar day (no zone shift); an intraday bar is a moment, read in IST.
const when = (date, withDay) => (String(date).length === 10
  ? new Date(date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
  : new Date(date).toLocaleString('en-IN', {
    ...(withDay ? { weekday: 'short', day: 'numeric', month: 'short' } : {}), hour: 'numeric', minute: '2-digit', timeZone: IST,
  }));
const compact = (v) => (v == null ? '—' : Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 }).format(v));

const Chip = ({ on, disabled, onClick, children, label }) => (
  <button type="button" aria-pressed={on} aria-label={label} disabled={disabled} onClick={onClick}
    className={`min-h-11 min-w-10 px-2 rounded-full text-[13px] font-medium tabular-nums transition-colors disabled:opacity-40 ${
      on ? 'bg-[var(--accent)] text-[var(--accent-ink)]' : 'text-[var(--text-muted)] hover:text-[var(--text)]'
    }`}>
    {children}
  </button>
);

/**
 * Price chart (lightweight-charts via PriceCanvas): candles or area, volume, a readout that follows the
 * crosshair, ranges 1D/1W (intraday feed, `days=1|5`) and 1M-5Y (daily bars). `closes` is any daily feed
 * utils/stock.js::toBars reads (candles, OHLCV bars, or close-only); `trades` your fills as B/S arrows;
 * `thesis` stop/target lines; news days as dots that open a NewsStrip. An index passes `currency="pts"`,
 * its own `intradayUrl` and `newsUrl={null}`.
 */
const TradingChart = ({ closes, trades, thesis, symbol, currency = 'INR', initialRange = '1D', intradayUrl, newsUrl, live }) => {
  const fmt = (v) => (currency === 'pts' ? Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : formatCurrency(v, currency));
  const newsFrom = newsUrl === undefined ? (symbol && endpoints.newsHistory(symbol)) : newsUrl;
  const dayFrom = intradayUrl || (symbol && endpoints.intraday(symbol));
  const hidden = usePrivacy();

  const daily = useMemo(() => toBars(closes, { daily: true }), [closes]);
  const chips = visibleRanges(daily.bars.length);
  const [picked, setRange] = usePref('nt_range', initialRange);
  const range = chips.includes(picked) ? picked : chips.at(-1);
  const spec = RANGES.find(([k]) => k === range)[1];
  const days = typeof spec === 'object' ? spec.days : null;

  const [loaded, setLoaded] = useState(null); // {symbol, days, rows}: another stock's or range's rows never show
  const [mode, setMode] = useState('candle');
  const [showNews, setShowNews] = useState(true);
  const [news, setNews] = useState(null); // {symbol, items}
  const [pickedDay, setPickedDay] = useState(null); // {symbol, date}
  const [hover, setHover] = useState(null);
  const [pinned, setPinned] = useState(null); // {symbol, date} of the tapped bar

  useEffect(() => {
    if (!symbol || !newsFrom) return undefined; // no markers: `news` stays null
    let gone = false;
    api.get(newsFrom)
      .then((res) => !gone && setNews({ symbol, items: (res.data.items || []).map(newsLean) }))
      .catch(() => !gone && setNews({ symbol, items: [] })); // markers are extra: the chart works without them
    return () => { gone = true; };
  }, [symbol, newsFrom]);

  useEffect(() => {
    if (!days || !symbol || !dayFrom) return undefined;
    let gone = false;
    const load = () => api.get(dayFrom, { params: { days } })
      .then((res) => !gone && setLoaded({ symbol, days, rows: res.data }))
      .catch(() => !gone && setLoaded((p) => (p?.symbol === symbol && p.days === days ? p : { symbol, days, rows: [] }))); // a failed poll keeps what is shown
    load();
    const timer = setInterval(load, INTRADAY_POLL_MS);
    return () => { gone = true; clearInterval(timer); };
  }, [days, symbol, dayFrom]);

  const intra = useMemo(
    () => (loaded?.symbol === symbol && loaded.days === days ? toBars(loaded.rows, { daily: false }) : null),
    [loaded, symbol, days],
  );
  const shown = useMemo(
    () => (days ? intra || { bars: [], ohlc: false }
      : { bars: daily.bars.slice(-spec), ohlc: daily.full.slice(-spec).every(Boolean) }), // candles if the shown bars have OHLC
    [days, intra, daily, spec],
  );
  const bars = shown.bars;
  const view = shown.ohlc ? mode : 'area';

  const tradeDots = useMemo(() => {
    if (days) return [];
    const have = new Set(bars.map((b) => b.date));
    return tradeMarkers(daily.bars, trades).filter((m) => have.has(m.date)).map((m) => ({ date: m.date, kind: m.side === 'SELL' ? 'sell' : 'buy' }));
  }, [days, bars, daily, trades]);
  const allNews = useMemo(() => (news?.symbol !== symbol ? [] : newsMarkers(bars, news.items)), [news, symbol, bars]);
  const { trusted } = useNewsTrust();
  const newsDots = useMemo(() => (showNews ? allNews : []), [showNews, allNews]); // stable: markers feed the canvas
  const markers = useMemo(
    () => [...tradeDots, ...newsDots.map((m) => ({ date: m.date, kind: 'news', direction: lean(m.direction), impact: m.impact }))],
    [tradeDots, newsDots, trusted], // eslint-disable-line react-hooks/exhaustive-deps -- lean() reads the trust store
  );
  const pickedMark = pickedDay?.symbol === symbol ? newsDots.find((m) => m.date === pickedDay.date) : null;
  const pickBar = (bar) => setPinned((p) => (!bar || p?.date === bar.date ? null : { symbol, date: bar.date }));
  const pick = (date) => setPickedDay((p) => (p?.symbol === symbol && p.date === date ? null : { symbol, date }));

  const target = thesis?.target;
  const stop = thesis?.stop;
  const lines = useMemo(() => (days ? [] : [
    target != null && { price: target, tone: 'gain', title: 'Target' },
    stop != null && { price: stop, tone: 'loss', title: 'Stop' },
  ].filter(Boolean)), [days, target, stop]);
  const baseline = days === 1 && bars.length ? prevClose(daily.bars, String(bars[0].date).slice(0, 10)) : null;

  // Readout: the hovered bar, else the latest; change is from the range's first bar (1D: the previous close).
  const last = bars.at(-1);
  // Re-read the hovered bar from the current bars: a poll may have replaced it.
  const hoverBar = hover ? bars.find((b) => b.date === hover.date) || null : null;
  const pinnedBar = pinned?.symbol === symbol ? bars.find((b) => b.date === pinned.date) || null : null;
  const shownBar = hoverBar || pinnedBar;
  const focus = hoverBar || pinnedBar || last;
  const from = baseline ?? bars[0]?.close;
  // At rest on 1D the readout is the price the page's hero shows, not the last 5-minute bar's close beside it.
  const price = !shownBar && days === 1 && typeof live === 'number' ? live : focus?.close;
  const change = focus && from != null ? { abs: price - from, pct: from ? ((price - from) / from) * 100 : 0 } : rangeChange(bars);
  const tone = !change || change.abs === 0 ? 'neutral' : change.abs > 0 ? 'gain' : 'loss';
  const sign = change?.abs > 0 ? '+' : '';
  const span = range === '1D' ? (marketPhase() === 'open' ? 'today' : 'last session') : `in ${range}`;

  return (
    <div>
      <div className="min-h-[60px]" aria-live="off">
        <div className="flex items-baseline gap-2 flex-wrap">
          <span className="text-[24px] font-semibold tabular-nums tracking-tight">{focus ? fmt(price) : '—'}</span>
          {change && (
            <span className={`text-[14px] font-medium tabular-nums ${toneText(tone)}`}>
              {sign}{fmt(change.abs)} ({sign}{change.pct.toFixed(2)}%)
            </span>
          )}
          <span className="text-[13px] text-[var(--text-muted)]">{shownBar ? when(shownBar.date, range === '1W') : span}</span>
        </div>
        <div className="text-[12px] text-[var(--text-muted)] tabular-nums h-5">
          {shownBar && shown.ohlc && <>O {fmt(shownBar.open)} · H {fmt(shownBar.high)} · L {fmt(shownBar.low)}{shownBar.volume ? ` · Vol ${compact(shownBar.volume)}` : ''}</>}
        </div>
      </div>

      {bars.length < 2 ? (
        <div className="h-[320px] sm:h-[420px] flex items-center justify-center text-[14px] text-[var(--text-muted)]">
          {days && !intra ? 'Loading…' : 'No price history for this range.'}
        </div>
      ) : (
        <div className="h-[320px] sm:h-[420px] -mx-1" role="img"
          aria-label={`Price, last ${fmt(last.close)}, ${change ? `${sign}${change.pct.toFixed(2)}%` : ''} ${span}; ${tradeDots.length} of your trades and ${newsDots.length} news days marked`}>
          <PriceCanvas bars={bars} mode={view} markers={markers} priceLines={lines} baseline={baseline} hidePrices={hidden}
            onCrosshair={setHover} onPickBar={pickBar} onPickDate={pick} />
        </div>
      )}

      <div role="group" aria-label="Chart range and type"
        className="mt-3 flex items-center gap-0.5 rounded-full bg-[var(--surface-2)] p-1 w-fit max-w-full overflow-x-auto">
        {chips.map((k) => <Chip key={k} on={range === k} onClick={() => { setRange(k); setHover(null); }}>{k}</Chip>)}
        <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-[var(--border)]" />
        <Chip on={view === 'candle'} disabled={!shown.ohlc} onClick={() => setMode(view === 'candle' ? 'area' : 'candle')}
          label={view === 'candle' ? 'Candles, switch to area' : 'Area, switch to candles'}>
          {view === 'candle' ? (
            <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" fill="currentColor"><rect x="2" y="4" width="3" height="6" /><rect x="3" y="1" width="1" height="12" /><rect x="9" y="3" width="3" height="5" /><rect x="10" y="1" width="1" height="11" /></svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M1 11 L5 6 L8 8 L13 2" /></svg>
          )}
        </Chip>
      </div>

      {pickedMark && <NewsStrip mark={pickedMark} onClose={() => setPickedDay(null)} />}
      {allNews.length > 0 && !pickedMark && (
        // Canvas dots are not focusable: the same news days as buttons, newest first, after the on/off switch.
        <ul aria-label="News days" className="mt-2 flex gap-1.5 overflow-x-auto pb-1">
          <li className="shrink-0">
            <Chip on={showNews} onClick={() => setShowNews((v) => !v)} label={showNews ? 'Hide news on chart' : 'Show news on chart'}>
              News <span className="text-[12px] opacity-70">{allNews.length}</span>
            </Chip>
          </li>
          {[...newsDots].reverse().map((m) => (
            <li key={m.date} className="shrink-0">
              <button type="button" onClick={() => pick(m.date)}
                aria-label={`${m.count} news ${m.count === 1 ? 'item' : 'items'} on ${when(m.date, true)}: ${m.items[0].title}`}
                className="min-h-11 px-3 rounded-full bg-[var(--surface-2)] text-[12px] font-medium tabular-nums inline-flex items-center gap-1.5 text-[var(--text-muted)] hover:text-[var(--text)]">
                <span aria-hidden="true" className={lean(m.direction) > 0 ? 'text-[var(--gain)]' : lean(m.direction) < 0 ? 'text-[var(--loss)]' : ''}>
                  {['▼', '◆', '▲'][lean(m.direction) + 1]}
                </span>
                {when(m.date, range === '1W')}{m.count > 1 ? ` · ${m.count}` : ''}
              </button>
            </li>
          ))}
        </ul>
      )}

      <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer"
        className="mt-1 min-h-11 inline-flex items-center text-[12px] text-[var(--text-muted)] hover:text-[var(--text)]">
        Charting by TradingView
      </a>

      {lines.length > 0 && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-[12px] text-[var(--text-muted)]">
          {lines.map((l) => (
            <li key={l.title} className="inline-flex items-center gap-1.5">
              <svg width="22" height="6" aria-hidden="true"><line x1="0" y1="3" x2="22" y2="3" stroke={`var(--${l.tone})`} strokeWidth="2" strokeDasharray="5 4" /></svg>
              {l.title} <span className="private">{fmt(l.price)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export default TradingChart;
