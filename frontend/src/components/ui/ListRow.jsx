import React from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { toneText } from './tone';
import StockIcon from './StockIcon';
import { markNav } from '../../utils/navDirection';

/** One list line: title + sub-line on the left, a value on the right. `to` links, `onClick` acts.
 *  `dense` is the 36 px trader-list row: more rows per glance, for lists only.
 *  `extra` sits under the sub-line, untruncated. Title and sub wrap (never clip a name or figure); the right value drops under them when the row is too narrow (a news item's impact chips).
 *  `privateValue={false}` for public figures (market quotes) that hide-amounts must not blur.
 *  `aside` is an interactive control rendered beside the row's link (a button inside an <a> is invalid).
 *  `symbol` leads the row with that stock's logo. */
const ListRow = ({ title, sub, extra, right, rightTone = 'neutral', to, onClick, chevron = true, dense = false, privateValue = true, symbol, aside }) => {
  const body = (
    <>
      {symbol && <StockIcon symbol={symbol} className={dense ? 'size-7' : 'size-8'} />}
      <div className="min-w-[8rem] flex-1">
        <div className={`${dense ? 'text-[14px]' : 'text-[15px]'} font-medium text-[var(--text)] break-words [overflow-wrap:anywhere]`}>{title}</div>
        {sub && <div className={`${dense ? 'text-[12px]' : 'text-[13px]'} text-[var(--text-muted)] break-words [overflow-wrap:anywhere]`}>{sub}</div>}
        {extra && <div className="mt-0.5">{extra}</div>}
      </div>
      {right != null && <div className={`${privateValue ? 'private ' : ''}figure-md shrink-0 ${dense ? 'text-[14px]' : 'text-[15px]'} tabular-nums ${toneText(rightTone)}`}>{right}</div>}
      {chevron && (to || onClick) && <ChevronRight className="w-4 h-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />}
    </>
  );
  const tap = to || onClick ? ' tap hover:bg-[var(--surface-2)] active:bg-[var(--surface-2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]' : '';
  const cls = `flex w-full flex-wrap items-center gap-x-3 gap-y-0 ${dense ? 'min-h-9 py-1' : 'min-h-14 py-2'} text-left border-b border-[var(--border)] last:border-b-0${tap}`;
  if (to) {
    const link = <Link to={to} viewTransition onClick={() => markNav('push')} className={aside ? cls.replace('w-full', 'min-w-0 flex-1') : cls}>{body}</Link>;
    // `aside` (an interactive chip) sits beside the link, never inside it.
    return aside ? <div className={`flex items-center gap-2 ${dense ? 'min-h-9' : 'min-h-14'} border-b border-[var(--border)] last:border-b-0 [&>a]:border-b-0`}>{link}{aside}</div> : link;
  }
  if (onClick) return <button type="button" onClick={onClick} className={cls}>{body}</button>;
  return <div className={cls}>{body}{aside}</div>;
};

export default ListRow;
