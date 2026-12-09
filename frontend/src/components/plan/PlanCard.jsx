import React from 'react';
import Card from '../ui/Card';
import Badge from '../ui/Badge';
import { headline, pct } from '../../utils/plan';
import ListRow from '../ui/ListRow';
import { dayMonth } from '../../utils/formatters';
import { stockPath } from '../../utils/stocks';
import { aiTradePath } from '../../utils/routes';

const Row = ({ symbol, label, right, warn, tradeFor }) => {
  const id = tradeFor?.(symbol);
  return <li><ListRow dense symbol={symbol} title={label} privateValue={false}
    sub={<span className={warn ? 'text-[var(--warn)]' : undefined}>{right}</span>}
    to={id ? aiTradePath(id) : stockPath(symbol)} /></li>;
};

/** The plan body: a `<details>` fold, or (open) a plain headline over the body. */
const Fold = ({ open, summary, children }) => open ? (
  <div><p className="mb-2 text-[15px] font-semibold text-[var(--text)]">{summary}</p>{children}</div>
) : (
  <details>
    <summary className="min-h-11 inline-flex items-center cursor-pointer text-[14px] font-semibold text-[var(--accent)]">{summary}</summary>
    {children}
  </details>
);

/** AI > Today: the daily rotation plan (GET /plan/today) as a collapsed card. Renders nothing without a plan. */
const PlanCard = ({ data, open = false, tradeFor }) => {
  const plan = data?.plan;
  if (!plan) return null;
  const head = open && !(plan.sells?.length || plan.buys?.length) && !plan.risk_off
    ? `Holding steady · next rebalance ${dayMonth(plan.next_rebalance)}`
    : headline(plan);
  return (
    <Card title={`AI plan · ${dayMonth(plan.date)}`} action={<Badge kind="neutral">{plan.live ? 'Live' : 'Paper'} · week {plan.week}</Badge>}>
      <Fold open={open} summary={head}>
        <div className="space-y-3 text-[15px] text-[var(--text)]">
          <p className="text-[13px] text-[var(--text-muted)]">
            Nifty {pct(plan.nifty_vs_200dma)} vs its 200-day average · {Math.round((plan.breadth || 0) * 100)}% of stocks above their 50-day.
            {!plan.enabled && ' Autopilot off: no new buys.'}
          </p>
          {(plan.sells?.length > 0 || plan.buys?.length > 0) && (
            <ul>
              {plan.sells.map((s) => <Row key={`s${s.symbol}`} tradeFor={tradeFor} symbol={s.symbol} label={`Sell ${s.symbol}`} right={s.why === 'risk_off' ? 'risk-off, to cash' : 'out of the top ranks'} />)}
              {plan.buys.map((b) => <Row key={`b${b.symbol}`} tradeFor={tradeFor} symbol={b.symbol} label={`Buy ${b.symbol}`} right={b.blocked ? `blocked: ${b.blocked}` : `${Math.round(b.weight * 100)}% of the book`} warn={!!b.blocked} />)}
            </ul>
          )}
          {plan.holdings?.length > 0 && (
            <ul>
              {plan.holdings.map((h) => (
                <Row key={h.symbol} tradeFor={tradeFor} symbol={h.symbol} label={h.symbol} warn={!!h.news}
                  right={`${pct(h.pnl_pct)}${h.rank ? ` · rank ${h.rank}` : ''}${h.news ? ` · ${h.news}` : ''}`} />
              ))}
            </ul>
          )}
          {Object.keys(plan.news_vetoed || {}).length > 0 && (
            <p className="text-[13px] text-[var(--text-muted)]">
              Skipped on news: {Object.entries(plan.news_vetoed).map(([s, why]) => `${s} (${why})`).join(', ')}
            </p>
          )}
          {!/rebalance/i.test(head) && <p className="text-[13px] text-[var(--text-muted)]">Next rebalance {dayMonth(plan.next_rebalance)}.</p>}
        </div>
      </Fold>
    </Card>
  );
};

export default PlanCard;
