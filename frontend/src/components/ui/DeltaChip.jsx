import React from 'react';
import { inr, pct } from './format';
import { usePref } from '../../utils/prefs';

/** Today's change as a pill: rupees, percent (1.65 = 1.65%), optional suffix. `toggle`: a tap flips between ₹ and % (pref `nt_delta`). */
const DeltaChip = ({ value, pct: p, suffix, format = inr, privateValue = true, toggle = false }) => {
  const [mode, setMode] = usePref('nt_delta', 'inr');
  if (typeof value !== 'number' && typeof p !== 'number') return null; // a suffix alone says nothing
  const dir = typeof value !== 'number' ? p : value;
  const up = dir > 0;
  const down = dir < 0;
  const bg = up ? '--gain-soft' : down ? '--loss-soft' : '--surface-2';
  const fg = up ? 'text-[var(--gain)]' : down ? 'text-[var(--loss)]' : 'text-[var(--text-muted)]';
  const cls = `${privateValue ? 'private ' : ''}inline-flex items-center gap-1 rounded-full px-3 py-1 text-[15px] font-semibold tabular-nums ${fg}`;
  const flip = toggle && typeof value === 'number' && typeof p === 'number';
  const pctOnly = flip && mode === 'pct';
  const arrow = (
    <>
      {up && <span aria-hidden="true">▲</span>}
      {down && <span aria-hidden="true">▼</span>}
    </>
  );
  const tail = suffix && <span className="font-medium text-[var(--text-muted)]"> {suffix}</span>;
  if (flip) {
    return (
      <button type="button" onClick={() => setMode(pctOnly ? 'inr' : 'pct')} aria-pressed={pctOnly}
              className={`${cls} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]`} style={{ background: `var(${bg})` }}>
        {arrow}
        {pctOnly ? pct(p / 100, { sign: true }) : format(value, { sign: true })}
        {tail}
        <span className="sr-only">{pctOnly ? '. Show in rupees' : '. Show in percent'}</span>
      </button>
    );
  }
  return (
    <span className={cls} style={{ background: `var(${bg})` }}>
      {arrow}
      {typeof value === 'number' && format(value, { sign: true })}
      {typeof p === 'number' && (typeof value === 'number' ? ` (${pct(p / 100, { sign: true })})` : pct(p / 100, { sign: true }))}
      {tail}
    </span>
  );
};

export default DeltaChip;
