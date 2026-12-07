import React from 'react';
import { px } from '../ideas/levels';

const at = (v, lo, hi) => Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100));

/** Where the price sits between the stop and the target; entry and mark are ticks. Null without both levels. */
const PositionBar = ({ stop, target, entry, mark }) => {
  if (typeof stop !== 'number' || typeof target !== 'number' || target === stop) return null;
  return (
    <div role="img" aria-label={`Price ${px(mark)} between stop ${px(stop)} and target ${px(target)}`}>
      <div className="relative h-1.5 rounded-full bg-[var(--surface-2)] overflow-hidden">
        <div className="absolute inset-y-0 left-0 w-1/4 bg-[var(--loss)] opacity-40" />
        <div className="absolute inset-y-0 right-0 w-1/4 bg-[var(--gain)] opacity-40" />
        {[[entry, '--text-muted'], [mark, '--text']].map(([v, c]) => typeof v === 'number' && (
          <span key={c} className="absolute inset-y-0 w-0.5 -translate-x-1/2" style={{ left: `${at(v, stop, target)}%`, background: `var(${c})` }} />
        ))}
      </div>
      <div className="private mt-1 flex justify-between text-[12px] text-[var(--text-muted)] tabular-nums">
        <span>Stop {px(stop)}</span><span>Target {px(target)}</span>
      </div>
    </div>
  );
};

export default PositionBar;
