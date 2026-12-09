import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDownUp, ChevronRight } from 'lucide-react';
import Card from '../ui/Card';
import Badge from '../ui/Badge';
import Skeleton from '../ui/Skeleton';
import ErrorLine from '../ui/ErrorLine';
import Empty from '../ui/Empty';
import { aiTradePath } from '../../utils/routes';
import { formatClock } from '../../utils/formatters';
import { Segmented } from '../settings/Fields';
import ChipRow from '../ui/ChipRow';
import { STATUSES, foldRefusals, tradeFor, groupActivity, sourceLabel, sources, tally } from '../../utils/activity';

/** AI -> Activity: the autopilot's orders and refusals (last 200) with their reasons, grouped by day, with a
 *  status and source filter and a sort. */
const DOT = { FILLED: 'bg-[var(--gain)]', SENT: 'bg-[var(--warn)]', REFUSED: 'bg-[var(--text-muted)]' };
const WORD = { FILLED: 'Filled', SENT: 'Sent', REFUSED: 'Refused' };

/** One order or refusal on one line: status dot, side quantity symbol, its time and source, the reason under it.
 *  Live rows say so; paper is the page's default and goes unsaid. */
export const Item = ({ r, trades }) => {
  const live = String(r.mode).toUpperCase() === 'LIVE';
  const id = tradeFor(r, trades);
  const Row = id ? Link : 'div';
  return (
    <li className="border-b border-[var(--border)] last:border-b-0">
    <Row {...(id ? { to: aiTradePath(id) } : {})} className={`flex gap-3 py-2.5 ${id ? 'tap min-h-11' : ''}`}>
      <span aria-hidden="true" className={`mt-[7px] w-2 h-2 shrink-0 rounded-full ${DOT[r.status] || 'bg-[var(--text-muted)]'}`} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-3">
          <span className="min-w-0 break-words [overflow-wrap:anywhere] text-[15px] text-[var(--text)]">
            <span className="sr-only">{WORD[r.status] || r.status}: </span>
            <span className={r.status === 'REFUSED' ? 'text-[var(--text-muted)]' : 'font-semibold'}>{r.side} {r.quantity} {r.symbol}</span>
            {live && <span className="ml-2 align-middle"><Badge kind="live">Live</Badge></span>}
          </span>
          <span className="shrink-0 text-[12px] tabular-nums text-[var(--text-muted)]">{[r.source && sourceLabel(r.source), r.at && formatClock(r.at)].filter(Boolean).join(' · ')}</span>
        </div>
        {r.reason && <p className="text-[13px] text-[var(--text-muted)]">{r.reason}</p>}
      </div>
    </Row>
    </li>
  );
};

/** One day: its fills and other orders, then its refusals folded behind "N refused · <commonest reason>" unless the
 *  Refused filter asked for them. */
export const Day = ({ label, list, fold, trades }) => {
  const [open, setOpen] = useState(false);
  const f = foldRefusals(list);
  const rows = fold ? f.shown : list;
  return (
    <Card title={label} action={<span className="text-[13px] text-[var(--text-muted)]">{tally(list)}</span>}>
      {rows.length > 0 && <ul>{rows.map((r, i) => <Item key={`${r.at}-${i}`} r={r} trades={trades} />)}</ul>}
      {fold && f.refused.length > 0 && (
        <>
          <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}
            className="tap mt-1 flex w-full min-h-11 items-center gap-2 rounded-[12px] text-left text-[14px] text-[var(--text-muted)] hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
            <ChevronRight className={`w-4 h-4 shrink-0 transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden="true" />
            <span className="min-w-0 break-words [overflow-wrap:anywhere]"><span className="font-semibold">{f.refused.length} refused</span>{f.reason && ` · ${f.reason}${f.reasonCount < f.refused.length ? ' and others' : ''}`}</span>
          </button>
          {open && <ul className="fade-in">{f.refused.map((r, i) => <Item key={`${r.at}-r${i}`} r={r} trades={trades} />)}</ul>}
        </>
      )}
    </Card>
  );
};


const Activity = ({ state, trades }) => {
  const [status, setStatus] = useState('all');
  const [source, setSource] = useState('all');
  const [sort, setSort] = useState('newest');
  if (state.error) return <ErrorLine message="Couldn't load the AI's activity." onRetry={state.retry} />;
  if (!state.loaded) return <Skeleton rows={4} />;
  const rows = state.data?.rows || [];
  if (rows.length === 0) return <Empty title="Nothing from the AI yet" body="Every order and refusal shows here with its reason, once the autopilot is on."
    action={<Link to="/settings/autopilot" className="inline-flex items-center min-h-11 px-4 rounded-[12px] bg-[var(--accent)] text-[var(--accent-ink)] text-[15px] font-semibold">Check autopilot in Settings</Link>} />;
  const groups = groupActivity(rows, { status, source, sort });
  return (
    <div className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Segmented label="Filter by result" options={STATUSES} value={status} onChange={setStatus} />
      <button type="button" onClick={() => setSort((v) => (v === 'newest' ? 'oldest' : 'newest'))} aria-label={`Sorted ${sort} first. Tap to reverse.`}
              className="tap inline-flex min-h-11 items-center gap-1.5 rounded-[12px] px-2 text-[14px] font-medium text-[var(--text-muted)]">
        <ArrowDownUp className="w-4 h-4" aria-hidden="true" />{sort === 'newest' ? 'Newest first' : 'Oldest first'}
      </button>
    </div>
    {sources(rows).length > 2 && <ChipRow label="Filter by source" options={sources(rows).map(([id, label]) => ({ id, label }))} value={source} onChange={setSource} />}
    {!groups.length && <Empty title="Nothing matches" body="No order or refusal fits these filters." />}
    {groups.map(([label, list]) => <Day key={label} label={label} list={list} fold={status === 'all'} trades={trades} />)}
    </div>
  );
};

export default Activity;
