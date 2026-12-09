import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import GradeTile from '../ui/GradeTile';
import StockIcon from '../ui/StockIcon';
import PickHero, { Facts, Move, Plan, STATUS, ring, rrText } from './PickHero';
import { GRADES, pickStatus, rankPicks } from '../../utils/ideas';
import { bareSymbol } from '../../utils/formatters';
import { stockPath } from '../../utils/stocks';

/**
 * One compact row: logo, symbol, grade, status word and the expected move. Tapping it opens it in place: the setup,
 * how sure, the time left, the levels line, Skip / Buy and a link to the idea's page. The symbol opens the stock.
 */
const Row = ({ idea, status, open, onToggle, onDone, index }) => (
  <li className="rise border-b border-[var(--border)] last:border-b-0" style={{ '--i': index }}>
    <div className="relative -mx-2 px-2 py-3 rounded-[12px] hover:bg-[var(--surface-2)]">
      <button type="button" aria-expanded={open} onClick={onToggle} aria-label={`${open ? 'Close' : 'Open'} the ${bareSymbol(idea.symbol)} pick`}
        className={`tap absolute inset-0 rounded-[12px] ${ring}`} />
      <div className="pointer-events-none relative flex items-center gap-3">
        <StockIcon symbol={idea.symbol} className="size-8" />
        <div className="min-w-0 flex-1 flex flex-wrap items-center gap-x-2">
          <Link to={stockPath(idea.symbol)} className={`pointer-events-auto inline-flex items-center min-h-11 min-w-0 break-words [overflow-wrap:anywhere] text-[15px] font-bold text-[var(--text)] underline-offset-4 hover:underline rounded-[6px] ${ring}`}>{bareSymbol(idea.symbol)}</Link>
          {GRADES[idea.grade] && <GradeTile grade={idea.grade} small />}
          {idea.side !== 'BUY' && <span className="text-[12px] font-bold uppercase tracking-[0.04em] text-[var(--loss)]">{idea.side}</span>}
          {!open && (status || rrText(idea)) && (
            <span className="basis-full flex flex-wrap items-center gap-x-2 text-[13px] tabular-nums text-[var(--text-muted)]">
              {status && (
                <span className={`inline-flex items-center gap-1.5 font-medium ${STATUS[status.kind]}`}>
                  <span aria-hidden="true" className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-current" />{status.label}
                </span>
              )}
              {rrText(idea) && <span>{status && <span aria-hidden="true">· </span>}{rrText(idea)}</span>}
            </span>
          )}
        </div>
        <Move idea={idea} status={status} className="text-[15px]" />
        <ChevronDown className={`w-4 h-4 shrink-0 text-[var(--text-muted)] transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </div>
    </div>
    {open && (
      <div className="fade-in space-y-2 pb-4">
        <Facts idea={idea} status={status} />
        {idea.setup && <p className="text-[14px] leading-snug text-[var(--text)]">{idea.setup}</p>}
        <Plan idea={idea} status={status} onDone={onDone} />
      </div>
    )}
  </li>
);

/**
 * Ideas' second lane, "New picks", best first (`utils/ideas.js::rankPicks`): engine ideas, then grades A and B, then
 * C (no edge yet) folded behind a toggle. The first engine/A/B idea not flagged alert (below stop, bad news) is the
 * Top pick card; the rest are compact rows, one open at a time.
 */
const PickList = ({ items, news, results, showUnproven, onToggleUnproven, hiddenCount, hiddenReason, onChanged }) => {
  const [openId, setOpenId] = useState(null);
  const { engine, ranked, unproven } = rankPicks(items);
  const statusOf = (idea) => {
    const key = bareSymbol(idea.symbol)?.toUpperCase();
    return pickStatus(idea, { news: news?.[key], results: results?.[key] });
  };
  const best = [...engine, ...ranked];
  const hero = best.find((i) => statusOf(i)?.kind !== 'alert');
  const done = () => { setOpenId(null); onChanged?.(); };
  const rows = (list) => list.filter((i) => i !== hero).map((idea, index) => (
    <Row key={idea.id} idea={idea} index={index} status={statusOf(idea)} open={openId === idea.id} onDone={done}
      onToggle={() => setOpenId((id) => (id === idea.id ? null : idea.id))} />
  ));
  return (
    <>
      {hero && <PickHero idea={hero} status={statusOf(hero)} onDone={done} />}
      {best.length > 0
        ? <ul>{rows(best)}</ul>
        : <p className="py-4 text-[14px] text-[var(--text-muted)]">No proven setup has fired right now. The ones below have no edge over the average stock so far.</p>}
      {unproven.length > 0 && (
        <div className="border-t border-[var(--border)]">
          <button type="button" aria-expanded={showUnproven} onClick={onToggleUnproven}
            className={`tap flex w-full items-center gap-3 min-h-12 text-left text-[14px] text-[var(--text-muted)] hover:text-[var(--text)] rounded-[12px] ${ring}`}>
            <span className="flex-1">{unproven.length} unproven pick{unproven.length > 1 ? 's' : ''} (C: no edge yet)</span>
            <ChevronDown className={`w-4 h-4 shrink-0 transition-transform ${showUnproven ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
          {showUnproven && <ul className="fade-in border-t border-[var(--border)]">{rows(unproven)}</ul>}
        </div>
      )}
      <p className="border-t border-[var(--border)] py-3 text-[12px] leading-snug text-[var(--text-muted)]" title={hiddenReason || undefined}>
        Buy near the entry, hold to the due date; the stop is only protection.
        {hiddenCount > 0 && ` ${hiddenCount} more kept back (top 3 per grade).`}
      </p>
    </>
  );
};

export default PickList;
