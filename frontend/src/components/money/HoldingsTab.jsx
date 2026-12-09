import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertTriangle, ArrowDown, ArrowUp, MoreHorizontal, Pause, Plus } from 'lucide-react';
import Card from '../ui/Card';
import Button from '../ui/Button';
import Empty from '../ui/Empty';
import ErrorLine from '../ui/ErrorLine';
import Skeleton from '../ui/Skeleton';
import ListRow from '../ui/ListRow';
import Sheet from '../ui/Sheet';
import DeltaChip from '../ui/DeltaChip';
import { inr } from '../ui/format';
import ImportFiles from './ImportFiles';
import useHoldings from './useHoldings';
import Rebalance from '../portfolio/Rebalance';
import OrderTicket from '../trading/OrderTicket';
import useSymbolNews from '../../hooks/useSymbolNews';
import { ImpactChips } from '../common/NewsImpacts';
import api, { endpoints } from '../../utils/api';
import { nextSort, sortHoldings, whyLine, dayFraction, allocation, MARKET_WHY } from '../../utils/money';
import { stockPath } from '../../utils/stocks';
import { markNav } from '../../utils/navDirection';
import { formatDateTime, formatQuantity } from '../../utils/formatters';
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

/** The list's header: tap a figure to sort by it, tap it again to reverse. */
const SortHead = ({ sort, onTap }) => (
  <div role="group" aria-label="Sort holdings by" className="grid grid-cols-4 border-b border-[var(--border)]">
    {SORTS.map(([id, label]) => {
      const on = sort.key === id;
      const Arrow = sort.dir === 'asc' ? ArrowUp : ArrowDown;
      return (
        <button key={id} type="button" aria-pressed={on} onClick={() => onTap(id)}
                aria-label={`Sort by ${label}${on ? (sort.dir === 'asc' ? ', smallest first' : ', biggest first') : ''}`}
                className={cn('tap inline-flex min-h-11 items-center justify-center gap-1 text-[13px] font-medium', on ? 'text-[var(--text)]' : 'text-[var(--text-muted)]')}>
          {label}{on && <Arrow className="w-3.5 h-3.5" aria-hidden="true" />}
        </button>
      );
    })}
  </div>
);

/** One holding: the whole row opens the stock (title symbol; weight, quantity and average under it; value and the
 *  rupee/percent gain at the right); its verdict, why and news analysis sit under that. The trailing "⋯" opens
 *  Sell / Buy more. A fund has no stock page and no ticket, so its row is static. */
const Row = ({ h, news, index, onActions }) => {
  const why = whyLine({ ...h, news });
  const mf = h.kind === 'MF';
  const qty = <span className="private">{formatQuantity(h.quantity)}</span>;
  const sub = (
    <>
      {h.weight_pct != null && <><span className="private">{h.weight_pct.toFixed(1)}%</span> · </>}
      {qty}{h.avg_price != null && <> @ <span className="private">{inr(h.avg_price)}</span></>}
    </>
  );
  const hasWhy = why !== MARKET_WHY;
  const extra = (h.verdict || hasWhy || news?.headline) && (
    <>
      {(h.verdict || hasWhy) && (
        <div className="text-[12px] text-[var(--text-muted)] min-w-0">
          {h.verdict && <span className="mr-2 inline-block align-middle"><VerdictPill v={h.verdict} /></span>}
          {hasWhy && <span className="line-clamp-2 [overflow-wrap:anywhere]">{why}</span>}
        </div>
      )}
      {news?.headline && <ImpactChips impacts={news.impacts} className="mt-1" />}
    </>
  );
  const right = (
    <span className="flex flex-col items-end gap-1">
      <span>{h.value != null ? inr(h.value) : '—'}</span>
    </span>
  );
  // The chip's toggle is a button: it sits beside the row's link (ListRow aside), not inside it.
  const chip = <DeltaChip value={h.pnl ?? undefined} pct={h.pnl_pct ?? undefined} toggle />;
  const rise = { className: 'rise', style: { '--i': index } };
  if (mf) return <div {...rise}><ListRow title={h.name || h.symbol} sub={sub} extra={extra} right={right} aside={chip} /></div>;
  // Stock row, three lines: logo + symbol ... value ... ⋯ / weight, qty, avg ... gain chip / verdict and why at full width.
  // Logo and value share line 1 with the symbol; the chip is a button, so it sits beside the sub-line link, not inside it.
  const link = 'tap min-w-0 flex-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] rounded-[8px]';
  return (
    <div {...rise} className="rise border-b border-[var(--border)] last:border-b-0 py-2">
      <div className="flex items-center gap-1">
        <Link to={stockPath(h.symbol)} viewTransition onClick={() => markNav('push')} className={`${link} flex min-h-11 items-center gap-3`}>
          <StockIcon symbol={h.symbol} className="size-8 shrink-0" />
          <span className="min-w-[4.5rem] flex-1 text-[15px] font-medium text-[var(--text)]"><span className="inline-flex flex-wrap items-center gap-x-1.5"><span className="[overflow-wrap:anywhere]">{h.symbol}</span><NewsDot entry={news} />{newsToday(news) && <Badge kind={newsTone(news) === 'neg' ? 'alert' : 'neutral'}>News</Badge>}</span></span>
          <span className="private figure-md shrink-0 text-[15px] tabular-nums">{right}</span>
        </Link>
        <button type="button" aria-label={`${h.symbol}: actions`} onClick={() => onActions(h)}
          className="tap inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-[12px] text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
          <MoreHorizontal className="w-5 h-5" aria-hidden="true" />
        </button>
      </div>
      <div className="flex items-center gap-1 pl-11">
        <Link to={stockPath(h.symbol)} viewTransition onClick={() => markNav('push')} className={`${link} text-[13px] text-[var(--text-muted)] [overflow-wrap:anywhere]`}>{sub}</Link>
        <span className="shrink-0">{chip}</span>
        <span className="w-11 shrink-0" aria-hidden="true" />
      </div>
      {extra && <div className="pl-11 pr-1 mt-1">{extra}</div>}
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
  const [actionsFor, setActionsFor] = useState(null); // the holding whose actions sheet is open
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
  const trade = (side) => { const h = actionsFor; setActionsFor(null); setTicket({ symbol: h.symbol, side, lastPrice: h.last_price ?? undefined }); };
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
                  {rows.map((h, i) => <Row key={h.isin || h.symbol} h={h} news={news?.[h.symbol]} index={i} onActions={setActionsFor} />)}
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

      <Sheet open={!!actionsFor} onClose={() => setActionsFor(null)} title={actionsFor?.symbol || ''}>
        {actionsFor && (
          <div>
            <ListRow title="Sell" onClick={() => trade('SELL')} />
            <ListRow title="Buy more" onClick={() => trade('BUY')} />
            <ListRow to={stockPath(actionsFor.symbol)} title="Your thesis" sub="On the stock's page" />
          </div>
        )}
      </Sheet>
      {ticket && <OrderTicket {...ticket} onClose={() => setTicket(null)} />}
    </div>
  );
};

export default HoldingsTab;
