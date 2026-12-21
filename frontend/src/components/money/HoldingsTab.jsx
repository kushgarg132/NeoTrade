import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertTriangle, ArrowDown, ArrowUp, ChevronDown, ChevronRight, Pause, Plus } from 'lucide-react';
import Card from '../ui/Card';
import Button from '../ui/Button';
import Empty from '../ui/Empty';
import ErrorLine from '../ui/ErrorLine';
import Skeleton from '../ui/Skeleton';
import ListRow from '../ui/ListRow';
import Sheet from '../ui/Sheet';
import Stat from '../ui/Stat';
import { inr, inrPaise, pct, tone } from '../ui/format';
import { toneText } from '../ui/tone';
import ImportFiles from './ImportFiles';
import useHoldings from './useHoldings';
import Rebalance from '../portfolio/Rebalance';
import OrderTicket from '../trading/OrderTicket';
import useSymbolNews from '../../hooks/useSymbolNews';
import { ImpactChips } from '../common/NewsImpacts';
import api, { endpoints } from '../../utils/api';
import { nextSort, sortHoldings, whyLine, dayFraction, dayRupees, dayTotals, allocation, MARKET_WHY } from '../../utils/money';
import { stockPath } from '../../utils/stocks';
import { markNav } from '../../utils/navDirection';
import { formatDateTime, formatQuantity } from '../../utils/formatters';
import { dayLabel } from '../../utils/lab';
import { cn } from '../../utils/cn';
import Badge, { Experimental } from '../ui/Badge';
import { hasNews, newsToday, tone as newsTone } from '../../utils/news';
import { useNewsTrust } from '../../hooks/useNewsTrust';
import StockIcon from '../ui/StockIcon';

// Sentiment dot beside the symbol: colour plus a screen-reader word (the "News" badge and why-line carry the text).
const DOT = { pos: ['bg-[var(--gain)]', 'news positive'], neg: ['bg-[var(--loss)]', 'news negative'] };
const NewsDot = ({ entry }) => {
  useNewsTrust();
  const d = DOT[newsTone(entry)];
  return d ? <span role="img" aria-label={d[1]} title={d[1]} className={`inline-block w-2 h-2 shrink-0 rounded-full ${d[0]}`} /> : null;
};

const SORTS = [['value', 'Value'], ['day', 'Today'], ['pnl', 'P&L'], ['weight', 'Weight']];
// Each verdict gets its own colour + icon, so Sell / Add / Hold read at a glance (icon covers colour-blind).
const VERDICT = {
  SELL: { label: 'Sell', Icon: ArrowDown, pill: 'bg-[var(--loss-soft)] text-[var(--loss)]', on: 'bg-[var(--loss)]' },
  ADD: { label: 'Add', Icon: Plus, pill: 'bg-[var(--gain-soft)] text-[var(--gain)]', on: 'bg-[var(--gain)]' },
  REVIEW: { label: 'Review first', Icon: AlertTriangle, pill: 'bg-[color-mix(in_oklab,var(--warn)_14%,var(--surface))] text-[var(--warn)]', on: 'bg-[var(--warn)]' },
  HOLD: { label: 'Hold', Icon: Pause, pill: 'bg-[var(--surface-2)] text-[var(--text-muted)]', on: 'bg-[var(--text-muted)]' },
  KEEP: { label: 'Keep', Icon: Pause, pill: 'bg-[var(--surface-2)] text-[var(--text-muted)]', on: 'bg-[var(--text-muted)]' },
};
const VERDICT_ORDER = ['SELL', 'REVIEW', 'ADD', 'HOLD', 'KEEP'];

const VerdictPill = ({ v }) => {
  const s = VERDICT[v];
  if (!s) return <div className="text-[12px] font-semibold text-[var(--text)]">{v}</div>;
  return (
    <span className={`mt-0.5 inline-flex items-center gap-1 rounded-full px-2 min-h-6 text-[12px] font-semibold ${s.pill}`}>
      <s.Icon className="w-3 h-3" aria-hidden="true" />{s.label}
    </span>
  );
};

const Chip = ({ on, onClick, children, onCls = 'bg-[var(--accent)]', offCls = 'text-[var(--text-muted)]' }) => (
  <button
    type="button"
    aria-pressed={on}
    onClick={onClick}
    className={cn(
      'min-h-11 px-3 shrink-0 rounded-full text-[14px] font-medium border',
      on ? `${onCls} text-[var(--accent-ink)] border-transparent` : `bg-[var(--surface)] ${offCls} border-[var(--border)]`
    )}
  >
    {children}
  </button>
);

// Desktop columns (from xl: beside the side rail, 1024px has no room for them); header and rows share this template,
// so figures line up. Narrower screens stack the same figures.
const GRID = 'xl:grid xl:grid-cols-[minmax(9rem,1.5fr)_7.5rem_6.5rem_7rem_7.5rem_6.5rem_4rem_1rem] xl:gap-x-3';
const COLS = [['name', 'Stock'], ['qty', 'Qty · avg'], ['ltp', 'Price'], ['day', 'Today'], ['pnl', 'Total P&L'], ['value', 'Value'], ['weight', 'Weight']];

const SortButton = ({ id, label, sort, onTap, className }) => {
  const on = sort.key === id;
  const Arrow = sort.dir === 'asc' ? ArrowUp : ArrowDown;
  const order = id === 'name' ? (sort.dir === 'asc' ? ', A to Z' : ', Z to A') : sort.dir === 'asc' ? ', smallest first' : ', biggest first';
  return (
    <button type="button" aria-pressed={on} onClick={() => onTap(id)} aria-label={`Sort by ${label}${on ? order : ''}`}
            className={cn('tap inline-flex min-h-11 items-center gap-1 text-[13px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] rounded-[8px]', on ? 'text-[var(--text)]' : 'text-[var(--text-muted)]', className)}>
      {label}{on && <Arrow className="w-3.5 h-3.5" aria-hidden="true" />}
    </button>
  );
};

/** The list's header: tap a figure to sort by it, tap it again to reverse. Four figures on a phone, every column on desktop. */
const SortHead = ({ sort, onTap }) => (
  <div role="group" aria-label="Sort holdings by" className="border-b border-[var(--border)]">
    <div className="grid grid-cols-4 xl:hidden">
      {SORTS.map(([id, label]) => <SortButton key={id} id={id} label={label} sort={sort} onTap={onTap} className="justify-center" />)}
    </div>
    <div className={cn('hidden', GRID)}>
      {COLS.map(([id, label]) => <SortButton key={id} id={id} label={label} sort={sort} onTap={onTap} className={id === 'name' ? 'justify-start' : 'justify-end'} />)}
    </div>
  </div>
);

/** A gain or loss with its arrow: rupees (masked by hide-amounts), then percent. Unknown is a dash, never a zero. */
const Move = ({ value, frac }) => {
  if (typeof value !== 'number') return <span className="text-[var(--text-muted)]">—</span>;
  const t = tone(value);
  return (
    <span className={cn('tabular-nums font-semibold', 'inline-flex flex-col', t === 'neutral' ? 'text-[var(--text-muted)]' : toneText(t))}>
      <span className="whitespace-nowrap">{t !== 'neutral' && <span aria-hidden="true">{t === 'gain' ? '▲' : '▼'} </span>}<span className="private">{inr(value, { sign: true })}</span></span>
      {typeof frac === 'number' && <span className="text-[13px] font-medium">{pct(frac, { sign: true })}</span>}
    </span>
  );
};

/** The tab's totals, from the same rows as the list, so they move with it on every poll. */
const Summary = ({ totals, rows }) => {
  const day = dayTotals(rows);
  const { invested, value, pnl, pnl_pct: pnlPct } = totals || {};
  return (
    <div className="mb-4 grid grid-cols-2 gap-x-4 gap-y-3 md:grid-cols-4">
      <Stat label="Today" value={<Move value={day.change} />} delta={day.pct != null ? pct(day.pct, { sign: true }) : null} tone={tone(day.change)} />
      <Stat label="Total P&L" value={<Move value={pnl} />} delta={pnlPct != null ? pct(pnlPct / 100, { sign: true }) : null} tone={tone(pnl)} />
      <Stat label="Invested" value={inr(invested)} />
      <Stat label="Value now" value={inr(value)} delta={day.up + day.down > 0 ? <span className="text-[var(--text-muted)]">{day.up} up · {day.down} down today</span> : null} />
    </div>
  );
};

const ring = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]';

/** What a tap opens under a row: the cost behind the figures, why, the news, then the trade buttons (stocks and ETFs only). */
const Detail = ({ h, news, onTrade }) => {
  const why = whyLine({ ...h, news });
  const mf = h.kind === 'MF';
  // The journal may date only some of the shares: then the date is a floor, not when the holding began.
  const dated = h.first_bought && `${h.covered_quantity >= h.quantity ? 'Held since' : 'Held since at least'} ${dayLabel(h.first_bought.slice(0, 10))}`;
  const facts = [
    h.invested != null && <>Invested <span className="private text-[var(--text)]">{inr(h.invested)}</span></>,
    h.close_price != null && <>Previous close <span className="text-[var(--text)]">{inrPaise(h.close_price)}</span></>,
    h.sector, dated,
  ].filter(Boolean);
  return (
    <div className="expand-in space-y-3 pt-1 pb-4 pl-11">
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] tabular-nums text-[var(--text-muted)]">{facts.map((f, i) => <span key={i}>{f}</span>)}</p>
      {why !== MARKET_WHY && <p className="text-[14px] leading-snug text-[var(--text)] [overflow-wrap:anywhere]">{why}</p>}
      {news?.headline && <ImpactChips impacts={news.impacts} />}
      {!mf && (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" onClick={() => onTrade(h, 'BUY')}>Buy more</Button>
          <Button variant="secondary" className="text-[var(--loss)]!" onClick={() => onTrade(h, 'SELL')}>Sell</Button>
          <Link to={stockPath(h.symbol)} viewTransition onClick={() => markNav('push')} className={`tap inline-flex min-h-11 items-center gap-1 rounded-[12px] px-3 text-[15px] font-semibold text-[var(--accent)] ${ring}`}>
            Open stock<ChevronRight className="w-4 h-4" aria-hidden="true" />
          </Link>
        </div>
      )}
    </div>
  );
};

/** One holding, today's and total P&L always both on show. The logo and name open the stock; a tap anywhere else opens
 *  `Detail` under the row. The row-wide toggle sits under the content (pointer-events off), so the name link stays tappable. */
const Row = ({ h, news, index, open, onToggle, onTrade }) => {
  const mf = h.kind === 'MF';
  const name = mf ? h.name || h.symbol : h.symbol;
  const title = <span className="text-[15px] font-semibold text-[var(--text)] [overflow-wrap:anywhere]">{name}</span>;
  const day = <Move value={dayRupees(h)} frac={dayFraction(h)} />;
  const total = <Move value={h.pnl} frac={h.pnl_pct != null ? h.pnl_pct / 100 : null} />;
  const chevron = <ChevronDown className={`chev w-4 h-4 shrink-0 text-[var(--text-muted)] ${open ? 'open' : ''}`} aria-hidden="true" />;
  const value = <span className="private figure-md text-[15px] text-[var(--text)]">{h.value != null ? inr(h.value) : '—'}</span>;
  const weight = h.weight_pct != null ? <span className="private">{h.weight_pct.toFixed(1)}%</span> : '—';
  const qty = <span className="private">{formatQuantity(h.quantity)}</span>;
  const avg = h.avg_price != null && inrPaise(h.avg_price);
  const price = h.last_price != null ? inrPaise(h.last_price) : '—';
  return (
    <div className="rise border-b border-[var(--border)] last:border-b-0" style={{ '--i': index }}>
      <div className="relative">
        <button type="button" aria-expanded={open} aria-label={`${name}: ${open ? 'hide' : 'show'} details${mf ? '' : ' and trade'}`} onClick={onToggle}
          className={`absolute inset-0 rounded-[12px] hover:bg-[var(--surface-2)] ${ring}`} />
        <div className={cn('pointer-events-none relative py-3 text-[13px] tabular-nums text-[var(--text-muted)] xl:items-center', GRID)}>
          <div className="flex items-center gap-3">
            {mf ? <span className="min-w-0 flex-1 pl-11">{title}</span> : (
              <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5">
                <Link to={stockPath(h.symbol)} viewTransition onClick={() => markNav('push')} className={`pointer-events-auto -my-1.5 inline-flex min-h-11 min-w-0 items-center gap-3 rounded-[8px] underline-offset-4 hover:underline ${ring}`}>
                  <StockIcon symbol={h.symbol} className="size-8" />{title}
                </Link>
                <NewsDot entry={news} />{newsToday(news) && <Badge kind={newsTone(news) === 'neg' ? 'alert' : 'neutral'}>News</Badge>}
                {h.verdict && <span className="hidden xl:inline"><VerdictPill v={h.verdict} /></span>}
              </span>
            )}
            <span className="shrink-0 xl:hidden">{value}</span>
            <span className="xl:hidden">{chevron}</span>
          </div>

          {/* Phone: the figures stacked under the name. */}
          <div className="space-y-2 pl-11 xl:hidden">
            <div className="flex flex-wrap justify-between gap-x-3">
              <span>{qty}{h.avg_price != null && <> @ {inr(h.avg_price)}</>} · now {price}</span>
              <span>{weight}</span>
            </div>
            <div className="grid grid-cols-2 gap-x-3 text-[14px]">
              <div><div className="text-[12px]">Today</div>{day}</div>
              <div><div className="text-[12px]">Total</div>{total}</div>
            </div>
            {h.verdict && <VerdictPill v={h.verdict} />}
          </div>

          {/* Desktop: one figure per column. */}
          <div className="hidden text-right xl:block"><div className="text-[14px] text-[var(--text)]">{qty}</div>{avg && <div>{avg}</div>}</div>
          <div className="hidden text-right text-[14px] text-[var(--text)] xl:block">{price}</div>
          <div className="hidden text-right text-[14px] xl:block">{day}</div>
          <div className="hidden text-right text-[14px] xl:block">{total}</div>
          <div className="hidden text-right xl:block">{value}</div>
          <div className="hidden text-right text-[14px] xl:block">{weight}</div>
          <span className="hidden xl:block">{chevron}</span>
        </div>
      </div>
      {open && <Detail h={h} news={news} onTrade={onTrade} />}
    </div>
  );
};

/** Where the money sits: the largest holdings as one stacked bar, with a legend. */
const Allocation = ({ rows }) => {
  const parts = allocation(rows);
  if (parts.length < 2) return null;
  const color = (i, last) => (last && parts.length > 6 ? 'var(--surface-2)' : `var(--chart-${(i % 6) + 1})`);
  return (
    <div className="mb-4">
      <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((p) => `${p.label} ${p.pct.toFixed(0)}%`).join(', ')}>
        {parts.map((p, i) => <span key={p.label} style={{ width: `${p.pct}%`, background: color(i, i === parts.length - 1) }} />)}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[12px] tabular-nums text-[var(--text-muted)]">
        {parts.map((p, i) => (
          <span key={p.label} className="inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full" style={{ background: color(i, i === parts.length - 1) }} aria-hidden="true" />
            <span className="max-w-[9rem] break-words [overflow-wrap:anywhere]">{p.label}</span> <span className="private">{p.pct.toFixed(0)}%</span>
          </span>
        ))}
      </div>
    </div>
  );
};

const HoldingsTab = () => {
  const [params, setParams] = useSearchParams();
  const { snapshot, loading, error, reload } = useHoldings({ poll: true });
  const [sort, setSort] = useState({ key: 'value', dir: 'desc' });
  const [ticket, setTicket] = useState(null);
  const [openRow, setOpenRow] = useState(null); // the one holding showing its detail
  const [importing, setImporting] = useState(false);
  const [reading, setReading] = useState(null);
  const [needsOnly, setNeedsOnly] = useState(false);
  const [newsOnly, setNewsOnly] = useState(false);
  const [verdict, setVerdict] = useState(null);
  const [needs, setNeeds] = useState(() => new Set());
  const plan = params.get('plan') === '1';

  useEffect(() => {
    api.get(endpoints.mine.actions).then((res) => setNeeds(new Set(res.data.map((a) => a.symbol)))).catch(() => {});
  }, []);

  const all = useMemo(() => snapshot?.holdings || [], [snapshot]);
  const { news } = useSymbolNews(all.filter((r) => r.kind === 'STOCK').map((r) => r.symbol));
  const counts = useMemo(() => all.reduce((m, r) => (r.verdict ? { ...m, [r.verdict]: (m[r.verdict] || 0) + 1 } : m), {}), [all]);
  const rows = useMemo(
    () => sortHoldings(all.filter((r) => (!needsOnly || needs.has(r.symbol)) && (!newsOnly || hasNews(news[r.symbol])) && (!verdict || r.verdict === verdict)).map((r) => ({ ...r, day_pct: dayFraction(r) })), sort.key, sort.dir),
    [all, needs, needsOnly, news, newsOnly, sort, verdict]
  );

  // Before the first daily review there is no snapshot (GET /portfolio is 404): read it now.
  const readNow = () => {
    setReading('busy');
    api.post(endpoints.portfolio.refresh)
      .then(() => { setReading(null); return reload(); })
      .catch((err) => setReading(err?.response?.data?.detail || 'Could not read your holdings.'));
  };
  const closePlan = () => setParams((p) => { const n = new URLSearchParams(p); n.delete('plan'); return n; }, { replace: true });
  const openPlan = () => setParams((p) => { const n = new URLSearchParams(p); n.set('plan', '1'); return n; }, { replace: true });
  const clearFilter = () => { setNeedsOnly(false); setNewsOnly(false); setVerdict(null); };
  const trade = (h, side) => { setTicket({ symbol: h.symbol, side, lastPrice: h.last_price ?? undefined }); };
  const asOf = snapshot?.holdings_as_of || snapshot?.stale_since;

  return (
    <div className="space-y-4">
      <Card
        title="Holdings"
        action={snapshot ? <Button variant="secondary" className="min-h-11" onClick={openPlan}>Plan new money</Button> : null}
      >
        {loading ? (
          <Skeleton rows={4} />
        ) : error ? (
          <ErrorLine message="Couldn't load your holdings." onRetry={() => reload()} />
        ) : !snapshot || all.length === 0 ? (
          <Empty
            title="No holdings yet"
            body={reading && reading !== 'busy' ? reading : 'Connect your broker and read your holdings, or import your trades and funds from files.'}
            action={
              <span className="flex flex-wrap justify-center gap-2">
                <Link to="/settings/brokers" className="inline-flex items-center justify-center min-h-11 px-4 rounded-[12px] bg-[var(--accent)] text-[var(--accent-ink)] text-[15px] font-semibold">Connect your broker</Link>
                <Button variant="secondary" onClick={readNow} disabled={reading === 'busy'}>{reading === 'busy' ? 'Reading…' : 'Read holdings now'}</Button>
                <Button variant="secondary" onClick={() => setImporting(true)}>Import files</Button>
              </span>
            }
          />
        ) : (
          <>
            <p className="text-[13px] text-[var(--text-muted)] mb-3 flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>{asOf ? `Holdings as of ${formatDateTime(asOf)}. Broker logged out: priced from market quotes.` : `${all.length} holdings · ${formatDateTime(snapshot.at)}`}</span>
              {Object.keys(counts).length > 0 && <span className="inline-flex items-center gap-1.5">Verdicts: <Experimental /></span>}
            </p>
            <Summary totals={snapshot.totals} rows={all} />
            <Allocation rows={all} />
            <div className="mb-2">
              <div className="-mr-4 flex min-w-0 flex-1 gap-2 overflow-x-auto pr-4" role="group" aria-label="Show">
                <Chip on={needsOnly} onClick={() => setNeedsOnly((v) => !v)}>Needs you</Chip>
                <Chip on={newsOnly} onClick={() => setNewsOnly((v) => !v)}>Has news</Chip>
                {VERDICT_ORDER.filter((v) => counts[v]).map((v) => {
                  const { label, Icon, on, pill } = VERDICT[v];
                  return (
                    <Chip key={v} on={verdict === v} onCls={on} offCls={pill.split(' ')[1]} onClick={() => setVerdict((cur) => (cur === v ? null : v))}>
                      <span className="inline-flex items-center gap-1 whitespace-nowrap"><Icon className="w-3.5 h-3.5" aria-hidden="true" />{label} · {counts[v]}</span>
                    </Chip>
                  );
                })}
              </div>
            </div>
            {rows.length === 0 ? (
              <Empty title="No holdings match" action={<Button onClick={clearFilter}>Clear filter</Button>} />
            ) : (
              <div>
                <SortHead sort={sort} onTap={(key) => setSort((cur) => nextSort(cur, key))} />
                {/* re-keyed on sort and filter so the list fades in (no tracking) */}
                <div key={`${sort.key}${sort.dir}${needsOnly}${newsOnly}${verdict}`} className="panel-in">
                  {rows.map((h, i) => {
                    const k = h.isin || h.symbol;
                    return <Row key={k} h={h} news={news?.[h.symbol]} index={i} open={openRow === k} onToggle={() => setOpenRow((o) => (o === k ? null : k))} onTrade={trade} />;
                  })}
                </div>
              </div>
            )}
          </>
        )}
      </Card>

      <Card>
        <ListRow title="Import trades or funds" sub="Zerodha tradebook CSV, CAMS or KFintech statement" onClick={() => setImporting(true)} />
      </Card>
      <Sheet open={importing} onClose={() => setImporting(false)} title="Import trades or funds">
        {importing && <ImportFiles onImported={() => reload()} />}
      </Sheet>

      <Sheet wide open={!!(plan && snapshot)} onClose={closePlan} title="Plan new money">
        {snapshot && <Rebalance snapshot={snapshot} onTrade={(t) => { closePlan(); setTicket(t); }} />}
      </Sheet>

      {ticket && <OrderTicket {...ticket} onClose={() => setTicket(null)} />}
    </div>
  );
};

export default HoldingsTab;
