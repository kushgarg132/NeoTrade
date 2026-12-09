import React from 'react';
import ListRow from '../ui/ListRow';
import PositionBar from './PositionBar';
import DeltaChip from '../ui/DeltaChip';
import useFlash from '../../utils/useFlash';
import { px } from '../ideas/levels';
import { stockPath } from '../../utils/stocks';
import { aiTradePath } from '../../utils/routes';
import { strategyName } from '../../utils/library';

const day = (d) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });

/** One held stock: strategy, live P&L, and under it the stop/target bar (trades) or the rebalance rank (rotation). */
const HoldingRow = ({ position: p, trade, planHolding, nextRebalance }) => {
  const stop = trade?.context?.stop;
  const target = trade?.context?.target;
  const hasBar = typeof stop === 'number' && typeof target === 'number';
  const known = p.unrealized_pnl != null;
  const flash = useFlash(p.unrealized_pnl);
  const mark = known ? p.avg_price + p.unrealized_pnl / p.quantity : p.avg_price;
  const pnl = p.unrealized_pnl;
  const note = hasBar ? null
    : planHolding?.rank && nextRebalance ? `Rank ${planHolding.rank} · rebalance ${day(nextRebalance)}`
    : nextRebalance ? `Rebalance ${day(nextRebalance)}` : null;
  return (
    <>
      <ListRow
        to={trade ? aiTradePath(trade.id) : stockPath(p.symbol)}
        title={<span className="flex items-center gap-2 min-w-0">
          <span className="break-words [overflow-wrap:anywhere]">{p.symbol}</span>
          {trade?.strategy && <span className="shrink-0 rounded-full bg-[var(--surface-2)] px-2 text-[12px] font-medium text-[var(--text-muted)]">{strategyName(trade.strategy)}</span>}
        </span>}
        symbol={p.symbol}
        dense
        sub={<span className="whitespace-nowrap">{p.quantity} @ <span className="private">{px(p.avg_price)}</span></span>}
        right={known ? null : '–'}
        aside={known ? <span className={`shrink-0 rounded-[8px] ${flash}`}><DeltaChip toggle value={pnl} pct={(pnl / (p.quantity * p.avg_price || 1)) * 100} /></span> : null}
        rightTone="neutral"
      />
      {hasBar && <div className="pl-10 pb-2"><PositionBar stop={stop} target={target} entry={p.avg_price} mark={mark} /></div>}
      {note && <p className="pl-10 pb-2 text-[12px] text-[var(--text-muted)]">{note}</p>}
    </>
  );
};

export default HoldingRow;
