import React from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import GradeTile from '../ui/GradeTile';
import StockIcon from '../ui/StockIcon';
import PickBar from './PickBar';
import LevelsLine from './LevelsLine';
import { GRADES, fromNow } from '../../utils/ideas';
import { ideaPath } from '../../utils/routes';
import { bareSymbol } from '../../utils/formatters';
import { stockPath } from '../../utils/stocks';
import { pct, tone } from '../ui/format';
import { toneText } from '../ui/tone';

// Status colour by pickStatus kind: a dot and the words, no pill.
export const STATUS = {
  alert: 'text-[var(--loss)]', unproven: 'text-[var(--warn)]', neutral: 'text-[var(--text-muted)]', proven: 'text-[var(--gain)]',
};
export const ring = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]';

/** How sure: a pick's chance up (an engine idea's composite score, if one ever comes back). */
export const sureText = (idea) => (idea.kind === 'p'
  ? (typeof idea.pUp === 'number' ? `${Math.round(idea.pUp * 100)}% up` : null)
  : (idea.score?.final != null ? `${Math.round(idea.score.final * 100)}/100` : null));

/** "27d left" for a pick past its first day, else its hold ("40d hold"). */
export const timeText = (idea) => (idea.kind === 'p' && idea.daysSince > 0 && idea.daysLeft != null ? `${idea.daysLeft}d left`
  : idea.horizon ? `${idea.horizon}d hold` : null);

/** Per stock, at today's price: where it sits against the buy zone (nothing once under the stop: the status says
 *  so) and the reward : risk if bought now. */
export const zoneText = (idea) => {
  const { zone } = fromNow(idea);
  if (zone == null || (idea.stop != null && idea.priceNow < idea.stop)) return null;
  return zone <= 0 ? 'in buy zone' : `${pct(zone, { dp: 1 })} above buy zone`;
};
export const rrText = (idea) => {
  const { rr } = fromNow(idea);
  return rr == null ? null : `reward ${rr.toFixed(1)}× risk`;
};

/** The expected move, toned; a pick under its stop gets no gain tone (the forecast no longer describes the trade). */
export const Move = ({ idea, status, className = '' }) => {
  const move = idea.headline?.value;
  const broken = status?.label === 'Below stop';
  return (
    <span className={`shrink-0 font-bold tabular-nums ${move != null && !broken ? toneText(tone(move)) : 'text-[var(--text-muted)]'} ${className}`}>
      {move != null ? pct(move, { sign: true, dp: 1 }) : '–'}
    </span>
  );
};

/** Status dot and word, then this stock's buy zone and reward : risk now, then the setup's chance up and the time left. */
export const Facts = ({ idea, status }) => (
  <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] tabular-nums text-[var(--text-muted)]">
    {status && (
      <span className={`inline-flex items-center gap-1.5 font-medium ${STATUS[status.kind]}`}>
        <span aria-hidden="true" className="inline-block h-1.5 w-1.5 rounded-full bg-current" />{status.label}
      </span>
    )}
    {[zoneText(idea), rrText(idea), sureText(idea), timeText(idea)].filter(Boolean).map((t) => <span key={t}><span aria-hidden="true">· </span>{t}</span>)}
  </span>
);

/** The trade plan and the pick's own actions (Skip / Buy ticket), then the idea's page. */
export const Plan = ({ idea, status, onDone }) => (
  <div className="space-y-3">
    <LevelsLine stop={idea.stop} zone={idea.entryZone} entry={idea.entry} target={idea.target} now={idea.priceNow} />
    {idea.kind === 'p' && <PickBar idea={idea} onDone={onDone} broken={status?.label === 'Below stop'} />}
    <Link to={ideaPath(idea.id)}
      className={`inline-flex items-center gap-0.5 min-h-11 text-[14px] font-semibold text-[var(--accent)] rounded-[10px] ${ring}`}>
      Details<ChevronRight className="w-4 h-4" aria-hidden="true" />
    </Link>
  </div>
);

/** The best pick on top: big move, the setup, its status, the plan and the actions, on an accent-tinted card. */
const PickHero = ({ idea, status, onDone }) => (
  <article aria-label={`Top pick: ${bareSymbol(idea.symbol)}`}
    className="mb-2 rounded-[16px] border border-[color-mix(in_srgb,var(--accent)_35%,var(--border))] bg-[color-mix(in_srgb,var(--accent)_7%,var(--surface))] p-4">
    <p className="text-[12px] font-bold uppercase tracking-[0.06em] text-[var(--accent)]">Top pick</p>
    <div className="mt-2 flex items-center gap-3">
      <StockIcon symbol={idea.symbol} className="size-11" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Link to={stockPath(idea.symbol)} className={`inline-flex items-center min-h-11 min-w-0 break-words [overflow-wrap:anywhere] text-[19px] font-bold text-[var(--text)] underline-offset-4 hover:underline rounded-[6px] ${ring}`}>{bareSymbol(idea.symbol)}</Link>
          {GRADES[idea.grade] && <GradeTile grade={idea.grade} small />}
          {idea.side !== 'BUY' && <span className="text-[12px] font-bold uppercase tracking-[0.04em] text-[var(--loss)]">{idea.side}</span>}
        </div>
      </div>
      <Move idea={idea} status={status} className="text-[26px] leading-none" />
    </div>
    <div className="mt-2"><Facts idea={idea} status={status} /></div>
    {idea.setup && <p className="mt-3 text-[14px] leading-snug text-[var(--text)]">{idea.setup}</p>}
    <div className="mt-3"><Plan idea={idea} status={status} onDone={onDone} /></div>
  </article>
);

export default PickHero;
