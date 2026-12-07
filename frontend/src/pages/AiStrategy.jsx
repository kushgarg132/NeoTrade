import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Card from '../components/ui/Card';
import Hero from '../components/ui/Hero';
import Stat from '../components/ui/Stat';
import Badge from '../components/ui/Badge';
import Skeleton from '../components/ui/Skeleton';
import ErrorLine from '../components/ui/ErrorLine';
import Empty from '../components/ui/Empty';
import ListRow from '../components/ui/ListRow';
import HoldingRow from '../components/ai/HoldingRow';
import { AXIS, GRID, SERIES } from '../components/ui/chartTheme';
import { useForward } from '../components/ForwardBadge';
import { useAuth } from '../context/AuthContext';
import useStored from '../hooks/useStored';
import api, { endpoints } from '../utils/api';
import { badgeFor } from '../utils/forward';
import { strategyRow, strategyStatus, verdictLine, equityPoints, closedTrades } from '../utils/aiDetail';
import { aiTradePath } from '../utils/routes';
import { strategyName, strategyAbout } from '../utils/library';
import { formatDateTime } from '../utils/formatters';
import { inr, pct, tone } from '../components/ui/format';
import { toneText } from '../components/ui/tone';

const TOOLTIP_STYLE = { background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, fontSize: 13 };
const BADGE = { Proven: 'proven', Parked: 'neutral', Paused: 'neutral', Unproven: 'unproven' };

/** /ai/strategy/:name: one AI strategy's record, status, backtest and every paper trade. */
const AiStrategy = () => {
  const name = useParams().name;
  const card = useStored(endpoints.analytics.scorecard('paper'));
  const today = useStored(endpoints.today);
  const trades = useStored(endpoints.trades({ strategy: name, venue: 'paper', limit: 500 }));
  const backtest = useStored(endpoints.backtest(name));
  const forward = useForward();
  // Picks are admin-only (routers/picks.py): only an admin's picks:* page asks for the setup's grade.
  const isAdmin = useAuth().user?.role === 'admin';
  const setup = isAdmin && name.startsWith('picks:') ? name.slice(6) : null;
  const picks = useStored(setup ? endpoints.picks.today : null);
  const study = (picks.data?.setups || []).find((s) => s.setup === setup);

  const row = strategyRow(card.data, name);
  const status = strategyStatus({ row, badge: badgeFor(forward, 'engine', name), paused: today.data?.autopilot?.paused, name });
  const bt = backtest.data;
  const n = forward.find((r) => r.source === 'engine' && r.name === name)?.n;
  const positions = useStored(endpoints.trading.positions('paper'));
  const [libCard, setLibCard] = useState(null);
  useEffect(() => {
    if (!name.startsWith('built:')) return undefined;
    let live = true;
    api.get(endpoints.strategyLibrary()).then((r) => live && setLibCard((r.data.strategies || []).find((c) => c.name === name) || null)).catch(() => {});
    return () => { live = false; };
  }, [name]);
  const about = strategyAbout(name, libCard);
  const points = trades.status === 'ok' ? equityPoints(trades.data) : [];
  const openRows = trades.status === 'ok' ? trades.data.filter((t) => t.status === 'OPEN') : [];
  const closed = trades.status === 'ok' ? closedTrades(trades.data) : null;

  return (
    <Layout>
      <PageHeader title={strategyName(name)} back="/ai?tab=record" backLabel="AI"
        right={card.status === 'ok' ? <Badge kind={BADGE[status.label]}>{status.label}</Badge> : null} />
      {about && <p className="text-[15px] text-[var(--text)] mb-3">{about}</p>}
      <div className="space-y-3">
        {!row || card.status !== 'ok' ? (
          <Card title="Paper record">
            {card.status === 'loading' ? <Skeleton rows={2} /> : card.status === 'error' || card.status === 'empty' ? (
              <ErrorLine message="Couldn't load this strategy's record." onRetry={card.retry} />
            ) : <Empty title="No trades yet" body="This strategy's net, open positions and result against NIFTY appear after its first paper trade." />}
          </Card>
        ) : (
          <Hero label="Total · paper" value={row.total ?? row.net} format={(v) => inr(v, { sign: true })}>
            <div className="grid grid-cols-2 gap-3 mt-3 sm:grid-cols-4">
              <Stat label="Closed" value={<span className={`private ${toneText(tone(row.net))}`}>{inr(row.net, { sign: true })}</span>} />
              <Stat label="Open" value={row.open ? <span className="private">{row.open} ({inr(row.unrealized, { sign: true })})</span> : '0'} />
              <Stat label="vs NIFTY" value={row.vs_nifty != null ? <span className={toneText(tone(row.vs_nifty))}>{inr(row.vs_nifty, { sign: true })}</span> : '–'} />
              <Stat label="Win rate" value={row.win_rate != null ? pct(row.win_rate, { dp: 0 }) : '–'} />
            </div>
            <p className="mt-3 text-[13px] text-[var(--text-muted)]">{verdictLine({ status: status.label, n })}</p>
          </Hero>
        )}

        {setup && picks.status === 'ok' && (
          <Card title="Setup study">
            <div className="grid grid-cols-2 gap-3">
              <Stat label="Grade" value={picks.data.grades?.[setup] || '–'} />
              <Stat label="t" value={study?.adjusted?.t != null ? Number(study.adjusted.t).toFixed(2) : '–'} />
            </div>
          </Card>
        )}

        <Card title="P&L">
          {trades.status === 'loading' ? <Skeleton rows={3} /> : trades.status !== 'ok' ? (
            <ErrorLine message="Couldn't load this strategy's trades." onRetry={trades.retry} />
          ) : points.length < 2 ? <p className="text-[13px] text-[var(--text-muted)]">The curve starts after its second closed trade</p> : (
            <div className="h-[160px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={points}>
                  <CartesianGrid {...GRID} />
                  <XAxis dataKey="date" {...AXIS} minTickGap={32} />
                  <YAxis {...AXIS} width={56} tickFormatter={(v) => inr(v)} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => inr(v, { sign: true })} />
                  <Line type="monotone" dataKey="net" stroke={SERIES[0]} strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        {openRows.length > 0 && (
          <Card title="Open now">
            {openRows.map((t) => {
              // No P&L figure when the position is missing or the symbol is held by more than one open trade.
              const shared = openRows.filter((o) => o.symbol === t.symbol).length > 1;
              const live = (positions.data || {})[t.symbol];
              const p = live && !shared ? live : { symbol: t.symbol, quantity: t.quantity, avg_price: t.entry_price, unrealized_pnl: null };
              return <HoldingRow key={t.id} position={p} trade={{ id: t.id, strategy: t.strategy, context: t.context }} />;
            })}
          </Card>
        )}

        {backtest.status === 'error' && <ErrorLine message="Couldn't load the backtest." onRetry={backtest.retry} />}
        {backtest.status === 'ok' && (
        <Card title="Backtest">
            <>
              <div className="flex items-center gap-2 mb-2">
                <Badge kind={bt.passed ? 'proven' : 'neutral'}>{bt.passed ? 'Passed' : 'Not passed'}</Badge>
                {bt.run_at && <span className="text-[13px] text-[var(--text-muted)]">{formatDateTime(bt.run_at)}</span>}
              </div>
              <div className="grid grid-cols-2 gap-3">
                {bt.total_trades != null && <Stat label="Trades" value={bt.total_trades} />}
                {bt.win_rate != null && <Stat label="Win rate" value={pct(bt.win_rate, { dp: 0 })} />}
                {bt.profit_factor != null && <Stat label="Profit factor" value={Number(bt.profit_factor).toFixed(2)} />}
                {bt.total_pnl != null && <Stat label="Total P&L" value={inr(bt.total_pnl, { sign: true })} />}
                {bt.max_drawdown != null && <Stat label="Max drawdown" value={pct(bt.max_drawdown, { dp: 1 })} />}
                {bt.sharpe_ratio != null && <Stat label="Sharpe ratio" value={Number(bt.sharpe_ratio).toFixed(2)} />}
              </div>
            </>
        </Card>
        )}

        <Card title="Closed trades">
          {trades.status === 'loading' ? <Skeleton rows={4} /> : trades.status !== 'ok' ? (
            <ErrorLine message="Couldn't load this strategy's trades." onRetry={trades.retry} />
          ) : closed.rows.length === 0 ? <Empty title="No closed trades yet" body="Each paper trade this strategy closes is listed here." /> : (<>
            <p className="text-[13px] text-[var(--text-muted)] mb-1">{closed.wins} of {closed.rows.length} made money</p>
            {closed.rows.map((t) => (
            <ListRow
              key={t.id}
              to={aiTradePath(t.id)}
              dense
              title={`${t.symbol} · ${t.side}`}
              sub={formatDateTime(t.entry_at)}
              right={inr(t.net, { sign: true })}
              rightTone={tone(t.net)}
            />
            ))}
          </>)}
        </Card>
      </div>
    </Layout>
  );
};

export default AiStrategy;
