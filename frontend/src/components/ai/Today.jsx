import React, { useCallback, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import Card from '../ui/Card';
import Skeleton from '../ui/Skeleton';
import ErrorLine from '../ui/ErrorLine';
import Empty from '../ui/Empty';
import PlanCard from '../plan/PlanCard';
import AiSummary from './AiSummary';
import HoldingRow from './HoldingRow';
import { Day } from './Activity';
import { useLoad } from '../ideas/useLoad';
import api, { endpoints } from '../../utils/api';
import { todayRows } from '../../utils/activity';
import { movers, openTrades } from '../../utils/aiDetail';

const day = (d) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });

/** AI > Today: the next move, what the AI did today, the biggest movers, and a way into the full log.
 *  `log`, `plan`, `positions` are the page's loaders ({ loaded, error, data, retry }). */
const Today = ({ log, plan, positions, onAllHoldings }) => {
  const summary = useLoad(useCallback(() => api.get(endpoints.summaries.activity).then((r) => r.data), []));
  // Open and closed paper trades: fills link to either, and positions map symbol -> open trade. A failed fetch leaves rows linking to the stock.
  const trades = useLoad(useCallback(() => api.get(endpoints.trades({ venue: 'paper', limit: 500 })).then((r) => r.data), []));
  const { reload } = trades;
  useEffect(() => { if (log.data) reload(); }, [log.data, reload]); // the log refreshes on autopilot events and the 60s poll
  const list = trades.data || [];
  const open = openTrades(list);
  const p = plan.data?.plan;
  const rows = todayRows(log.data?.rows);
  const top = movers(positions.data);
  return (
    <div className="space-y-3">
      {plan.error ? <ErrorLine message="Couldn't load the AI's plan." onRetry={plan.retry} />
        : !plan.loaded ? <Card><Skeleton rows={3} /></Card> : <PlanCard data={plan.data} open tradeFor={(sym) => open[sym]?.id ?? null} />}

      {log.error ? <ErrorLine message="Couldn't load the AI's activity." onRetry={log.retry} />
        : !log.loaded ? <Card title="What it did today"><Skeleton rows={3} /></Card>
        : rows.length === 0 ? (
          <Card title="What it did today">
            <Empty title="Nothing yet today" body={p?.next_rebalance ? `Next rebalance ${day(p.next_rebalance)}.` : 'The AI acts when the market opens.'} />
          </Card>
        ) : <Day label="What it did today" list={rows} fold trades={list} />}
      <AiSummary title="What the AI did today and why" state={summary} emptyBody="Written after the close on days the AI acts or plans." />

      {positions.error ? <ErrorLine message="Couldn't load the AI's positions." onRetry={positions.retry} />
        : !positions.loaded ? <Card title="Movers"><Skeleton rows={3} /></Card>
        : top.length > 0 && (
          <Card title="Movers" action={<button type="button" onClick={onAllHoldings} className="tap inline-flex min-h-11 items-center text-[14px] font-semibold text-[var(--accent)]">All holdings ›</button>}>
            {top.map((pos) => (
              <HoldingRow key={pos.symbol} position={pos} trade={open[pos.symbol]}
                planHolding={(p?.holdings || []).find((h) => h.symbol === pos.symbol)} nextRebalance={p?.next_rebalance} />
            ))}
          </Card>
        )}

      <Link to="/ai/activity" className="tap flex min-h-11 w-full items-center justify-between rounded-[12px] px-1 text-[15px] font-semibold text-[var(--accent)]">
        Full log <ChevronRight className="w-4 h-4" aria-hidden="true" />
      </Link>
    </div>
  );
};

export default Today;
