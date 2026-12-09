import React, { useCallback, useEffect, useState } from 'react';
import Term from '../components/ui/Term';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Card from '../components/ui/Card';
import Tabs, { TabPanel, useTabParam } from '../components/ui/Tabs';
import Hero from '../components/ui/Hero';
import DeltaChip from '../components/ui/DeltaChip';
import StillLoading from '../components/ui/StillLoading';
import ErrorLine from '../components/ui/ErrorLine';
import Skeleton from '../components/ui/Skeleton';
import Empty from '../components/ui/Empty';
import Button from '../components/ui/Button';
import Badge from '../components/ui/Badge';
import { Link } from 'react-router-dom';
import { inr, pct, tone } from '../components/ui/format';
import { toneText } from '../components/ui/tone';
import OverviewTab from '../components/money/OverviewTab';
import HoldingsTab from '../components/money/HoldingsTab';
import TaxTab from '../components/money/TaxTab';
import JournalTab from '../components/money/JournalTab';
import api, { endpoints } from '../utils/api';
import { useReconnect } from '../hooks/useStream';
import { formatXirr, holdingsStale } from '../utils/mine';
import { asOf, formatDateTime } from '../utils/formatters';
import useLivePoll from '../hooks/useLivePoll';

const LIVE_POLL_MS = 10_000;

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'holdings', label: 'Holdings' },
  { id: 'tax', label: 'Tax' },
  { id: 'journal', label: 'Journal' },
];
const IDS = TABS.map((t) => t.id);

/** Money: what you own, what it did today and against NIFTY, then Holdings, Tax and Journal as tabs. */
const Money = () => {
  const [tab, setTab] = useTabParam(IDS);
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState(null);
  const [slow, setSlow] = useState(false);
  const [scrub, setScrub] = useState(null); // { date, value, label } while a finger/cursor is on the value curve

  const load = useCallback((fresh = false) =>
    api
      .get(endpoints.mine.overview, { cache: !fresh })
      .then((res) => (setOverview(res.data), setError(null)))
      .catch((err) => setError(err?.response?.data?.detail || 'Could not load your account.')), []);
  useEffect(() => { load(); }, [load]);
  // Past 10 s with nothing yet: say so calmly instead of an endless skeleton.
  useEffect(() => {
    if (overview || error) return undefined;
    const t = setTimeout(() => setSlow(true), 10000);
    return () => clearTimeout(t);
  }, [overview, error]);
  // The hero is the live account value (the server's pulse is shared for 10 s).
  useLivePoll(() => load(true), LIVE_POLL_MS);
  useReconnect(load);

  const h = overview?.headline;
  // When the value was read: "as of 14:02" in session, "Market closed · last close" after (the Stale badge covers a logged-out broker).
  const fresh = error && h ? { text: "Couldn't refresh", stale: true } : asOf(h?.as_of);
  const xirrAhead = typeof h?.xirr === 'number' && typeof h?.nifty_xirr === 'number' ? h.xirr - h.nifty_xirr : null;
  return (
    <Layout>
      <PageHeader title="Portfolio" />
      <div className="space-y-4">
        {h ? (
          <Hero label="Your account" value={scrub ? scrub.value : h.value}
            action={scrub ? <span className="text-[12px] tabular-nums text-[var(--text-muted)]">on {scrub.label}</span> : !holdingsStale(h.holdings_as_of) && fresh && <span className={`text-[12px] tabular-nums ${fresh.stale ? 'text-[var(--warn)]' : 'text-[var(--text-muted)]'}`}>{fresh.text}</span>}
            change={<DeltaChip value={h.day_change} pct={h.day_change_pct} suffix="today" />}>
            {holdingsStale(h.holdings_as_of) && (
              <div className="mt-3"><Badge kind="unproven">Stale · {formatDateTime(h.holdings_as_of)}</Badge></div>
            )}
            <p className="mt-4 border-t border-[var(--border)] pt-3 text-[13px] tabular-nums text-[var(--text-muted)]">
              Total gain <span className={`private font-semibold ${toneText(tone(h.pnl))}`}>{inr(h.pnl, { sign: true })}</span>{' '}<span className="private">{h.pnl_pct != null ? pct(h.pnl_pct / 100, { sign: true }) : '—'}</span>
              {' · '}<Term id="xirr">XIRR</Term> <span className={`font-semibold ${xirrAhead == null ? 'text-[var(--text)]' : toneText(tone(xirrAhead))}`}>{formatXirr(h.xirr)}</span>{xirrAhead != null && xirrAhead !== 0 && <span className="text-[var(--text-muted)]"> ({xirrAhead > 0 ? 'ahead of' : 'behind'} NIFTY)</span>}
              {' · '}NIFTY XIRR <span className="font-semibold text-[var(--text)]">{formatXirr(h.nifty_xirr)}</span>
            </p>
            <p className="text-[12px] text-[var(--text-muted)] mt-2">
              {holdingsStale(h.holdings_as_of)
                ? 'Broker logged out: these figures are not live.'
                : <>Put in <span className="private">{inr(h.value - h.pnl)}</span> · NIFTY = the same rupees on the same days</>}
            </p>
          </Hero>
        ) : (
          <Card>
            {error ? (
              <ErrorLine message={error} onRetry={load} />
            ) : !overview ? (
              slow ? <StillLoading onRetry={() => load(true)} /> : <Skeleton rows={3} />
            ) : (
              <Empty
                title="Nothing here yet"
                body="Connect your broker and your holdings and trades come in on their own, or import your trades and mutual funds from files."
                action={
                  <span className="flex flex-wrap justify-center gap-2">
                    <Link to="/settings/brokers" className="inline-flex items-center justify-center min-h-11 px-4 rounded-[12px] bg-[var(--accent)] text-[var(--accent-ink)] text-[15px] font-semibold">Connect your broker</Link>
                    <Button variant="secondary" onClick={() => setTab('holdings')}>Import files</Button>
                  </span>
                }
              />
            )}
          </Card>
        )}

        <Tabs tabs={TABS} value={tab} onChange={setTab} label="Portfolio sections" />

        <TabPanel id={tab}>
          {tab === 'overview' && <OverviewTab headline={h} overview={overview} onScrub={setScrub} />}
          {tab === 'holdings' && <HoldingsTab />}
          {tab === 'tax' && <TaxTab onImport={() => setTab('holdings')} />}
          {tab === 'journal' && <JournalTab onImport={() => setTab('holdings')} />}
        </TabPanel>
      </div>
    </Layout>
  );
};

export default Money;
