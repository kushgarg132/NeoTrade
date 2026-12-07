import React, { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Card from '../components/ui/Card';
import Hero from '../components/ui/Hero';
import DeltaChip from '../components/ui/DeltaChip';
import PositionBar from '../components/ai/PositionBar';
import Stat from '../components/ui/Stat';
import Badge from '../components/ui/Badge';
import Skeleton from '../components/ui/Skeleton';
import ErrorLine from '../components/ui/ErrorLine';
import Empty from '../components/ui/Empty';
import TradingChart from '../components/stock/TradingChart';
import useStockAnalysis from '../components/stock/useStockAnalysis';
import useStored from '../hooks/useStored';
import { endpoints } from '../utils/api';
import { tradeSummary, reasonText, weightText } from '../utils/aiDetail';
import { stockPath } from '../utils/stocks';
import { strategyPath } from '../utils/routes';
import { strategyName } from '../utils/library';
import { formatDateTime } from '../utils/formatters';
import { inr } from '../components/ui/format';
import { px } from '../components/ideas/levels';
import StockIcon from '../components/ui/StockIcon';

const day = (v) => String(v).slice(0, 10);
const shortDay = (v) => (v ? new Date(v).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' }) : '');

/** /ai/trade/:id: one AI paper trade, from entry to exit, with the signal behind it. */
const AiTrade = () => {
  const id = useParams().id;
  const [open, setOpen] = useState(false); // only an open trade is re-read
  const trade = useStored(endpoints.trade(id), { liveMs: open ? 60_000 : undefined });
  const t = trade.data;
  const isOpen = t?.status === 'OPEN';
  useEffect(() => { setOpen(isOpen); }, [isOpen]);
  const needsPlan = isOpen && t?.strategy === 'rotation' && typeof t?.context?.stop !== 'number';
  const plan = useStored(needsPlan ? endpoints.planToday : null);
  const { quick } = useStockAnalysis(t?.symbol, { ai: false });

  const closes = useMemo(
    () => (quick.data?.price_data || []).map((c) => ({ date: day(c.timestamp), close: Number(c.close) })),
    [quick.data],
  );
  const markers = useMemo(() => {
    if (!t) return [];
    const out = [{ date: day(t.entry_at), side: t.side, price: t.entry_price }];
    if (t.exit_at) out.push({ date: day(t.exit_at), side: t.side === 'BUY' ? 'SELL' : 'BUY', price: t.exit_price });
    return out;
  }, [t]);

  if (trade.status === 'empty') {
    return (
      <Layout>
        <PageHeader title="Not found" back="/ai" backLabel="AI" />
        <Empty title="Not found" body="This trade doesn't exist." action={<Link to="/ai" className="inline-flex items-center min-h-11 px-4 text-[15px] font-semibold text-[var(--accent)]">Back to AI</Link>} />
      </Layout>
    );
  }
  if (trade.status !== 'ok') {
    return (
      <Layout>
        <PageHeader title="Trade" back="/ai" backLabel="AI" />
        {trade.status === 'loading' ? <Skeleton rows={5} /> : <ErrorLine message="Couldn't load this trade." onRetry={trade.retry} />}
      </Layout>
    );
  }

  const s = tradeSummary(t);
  const c = t.context || {};
  const score = c.score;
  const levels = [
    c.stop != null && ['Stop', px(c.stop)],
    c.target != null && ['Target', px(c.target)],
    c.max_hold_days != null && ['Max hold', `${c.max_hold_days}d`],
    c.trail_atr != null && ['Trail', `${c.trail_atr} x ATR`],
  ].filter(Boolean);

  const hasLevels = typeof c.stop === 'number' && typeof c.target === 'number';
  const planHolding = plan.data?.plan?.holdings?.find((h) => h.symbol === t.symbol);
  const planLine = needsPlan && plan.status === 'ok' && plan.data?.plan
    ? `${planHolding?.rank != null ? `Rank ${planHolding.rank} · ` : ''}next rebalance ${shortDay(plan.data.plan.next_rebalance)} · sells if it drops out of the top ranks`
    : null;
  const weight = weightText(c.weight);

  return (
    <Layout>
      <PageHeader
        title={<Link to={stockPath(t.symbol)} className="flex min-w-0 items-center gap-2.5"><StockIcon symbol={t.symbol} className="size-8 rounded-[8px] p-0.5" /><span className="truncate">{t.symbol} · {t.side}</span></Link>}
        back={t.strategy ? strategyPath(t.strategy) : '/ai'}
        backLabel={t.strategy ? strategyName(t.strategy) : 'AI'}
        right={t.venue === 'live' ? <Badge kind="live">Live</Badge> : <Badge kind="paper">Paper</Badge>}
      />
      <div className="space-y-3">
        <Hero
          label={s.open ? `Unrealised · open ${s.held}` : 'Net after charges'}
          value={s.open ? (s.unrealized ?? t.entry_price * t.quantity) : s.net}
          format={(v) => (s.open && s.unrealized == null ? '–' : inr(v, { sign: true }))}
          change={s.ret != null ? <DeltaChip pct={s.ret * 100} /> : s.open ? <span className="text-[13px] text-[var(--text-muted)]">Price not in yet</span> : null}
        >
          {s.open ? (
            hasLevels ? <div className="mt-3"><PositionBar stop={c.stop} target={c.target} entry={t.entry_price} mark={t.mark} /></div>
              : planLine && <p className="mt-3 text-[13px] text-[var(--text-muted)]">{planLine}</p>
          ) : (
            <p className="mt-3 text-[13px] text-[var(--text-muted)]">{`Closed ${shortDay(t.exit_at)}${t.exit_reason ? ` · ${t.exit_reason}` : ''}`}</p>
          )}
        </Hero>
        <Card title="Result" action={s.open ? <Badge kind="neutral">Open</Badge> : null}>
          <div className="grid grid-cols-2 gap-3">
            <Stat label="Entry" value={px(t.entry_price)} delta={formatDateTime(t.entry_at)} />
            <Stat label="Exit" value={s.open ? 'Open' : px(t.exit_price)} delta={s.open ? null : formatDateTime(t.exit_at)} />
            <Stat label="Quantity" value={t.quantity} />
            <Stat label="Held" value={s.held} />
            {!s.open && <Stat label="Gross" value={inr(s.gross, { sign: true })} />}
            <Stat label="Costs" value={inr(s.costs)} />
            {t.exit_reason && <Stat label="Exit reason" value={t.exit_reason} />}
          </div>
        </Card>

        <Card title="Chart">
          {closes.length >= 2 ? (
            <TradingChart closes={closes} trades={markers} thesis={{ stop: c.stop, target: c.target }} symbol={t.symbol} initialRange="1Y" />
          ) : quick.loading ? <Skeleton rows={5} /> : <Empty title="No price data" body={`Price history for ${t.symbol} appears here.`} />}
        </Card>

        <Card title="Why it traded">
          {levels.length === 0 && !c.reason_codes?.length && !score && !weight ? (
            <p className="text-[14px] text-[var(--text)]">
              {t.strategy ? <>Placed by <Link to={strategyPath(t.strategy)} className="font-semibold text-[var(--accent)]">{strategyName(t.strategy)}</Link></> : 'Placed by hand'}
            </p>
          ) : (
            <>
              {c.reason_codes?.map((r) => <p key={r} className="text-[14px] text-[var(--text)] mb-2">{reasonText(r, c)}</p>)}
              {score && (
                <p className="text-[14px] text-[var(--text)] mb-2">
                  Score: rules {score.rule?.toFixed?.(2) ?? '–'} · AI {score.ai?.toFixed?.(2) ?? '–'} · final {score.final?.toFixed?.(2) ?? '–'}
                </p>
              )}
              {(weight || levels.length > 0) && (
                <div className="grid grid-cols-2 gap-3 mt-3">
                  {weight && <Stat label="Weight" value={weight} />}
                  {levels.map(([l, v]) => <Stat key={l} label={l} value={v} />)}
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </Layout>
  );
};

export default AiTrade;
