import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Tabs, { TabPanel, useTabParam } from '../components/ui/Tabs';
import ErrorLine from '../components/ui/ErrorLine';
import StillLoading from '../components/ui/StillLoading';
import Card from '../components/ui/Card';
import Hero from '../components/ui/Hero';
import DeltaChip from '../components/ui/DeltaChip';
import Skeleton from '../components/ui/Skeleton';
import Scoreboard from '../components/ai/Scoreboard';
import RotationScorecard from '../components/ai/RotationScorecard';
import Positions from '../components/ai/Positions';
import Today from '../components/ai/Today';
import { aiTab } from '../utils/aiDetail';
import StopAi from '../components/ai/StopAi';
import { useForward } from '../components/ForwardBadge';
import api, { endpoints } from '../utils/api';
import { useRefetchOn, useReconnect, useTopic } from '../hooks/useStream';
import useLivePoll from '../hooks/useLivePoll';
import { inr } from '../components/ui/format';
import { aiBook } from '../utils/ai';
import { asOf } from '../utils/formatters';

const IDS = ['today', 'holdings', 'record'];
const TABS = [{ id: 'today', label: 'Today' }, { id: 'holdings', label: 'Holdings' }, { id: 'record', label: 'Record' }];

/** One independent fetch: a failing section never blanks the page. */
const useLoad = (fetcher) => {
  const [s, setS] = useState({ loaded: false, error: false, data: null, slow: false });
  useEffect(() => {
    if (s.loaded) return undefined;
    const t = setTimeout(() => setS((p) => (p.loaded ? p : { ...p, slow: true })), 10000);
    return () => clearTimeout(t);
  }, [s.loaded]);
  const load = useCallback(() => {
    fetcher().then((data) => setS({ loaded: true, error: false, slow: false, data, at: Date.now() }))
      .catch(() => setS((p) => ({ ...p, loaded: true, error: true })));
  }, [fetcher]);
  useEffect(load, [load]);
  return { ...s, retry: () => { setS((p) => ({ ...p, loaded: false, error: false, slow: false })); load(); }, reload: load };
};
const get = (url) => () => api.get(url).then((r) => r.data);
const f = {
  today: get(endpoints.today),
  pnl: get(endpoints.analytics.pnl('paper')),
  card: get(endpoints.analytics.scorecard('paper')),
  positions: get(endpoints.trading.positions('paper')),
  log: get(endpoints.settings.autopilotLog),
  overview: get(endpoints.mine.overview),
  plan: get(endpoints.planToday),
};

const Ai = () => {
  const [tab, setTab] = useTabParam(IDS, 'today', 'tab', aiTab);
  const today = useLoad(f.today);
  const pnl = useLoad(f.pnl);
  const card = useLoad(f.card);
  const positions = useLoad(f.positions);
  const log = useLoad(f.log);
  const overview = useLoad(f.overview);
  const plan = useLoad(f.plan);
  const forward = useForward();
  const [stopped, setStopped] = useState(false);

  useTopic('pnl', (m) => m.data?.paper && pnl.reload());
  useRefetchOn(['positions', 'trades'], () => { positions.reload(); card.reload(); });
  useRefetchOn(['autopilot'], () => { log.reload(); plan.reload(); });
  useReconnect(() => { today.reload(); pnl.reload(); });
  // Open positions are marked to market: their unrealised figure moves without any trade event.
  useLivePoll(() => { today.reload(); pnl.reload(); positions.reload(); log.reload(); plan.reload(); }, 60_000);

  const ap = today.data?.autopilot;
  const on = ap?.enabled && !stopped;
  const { value, day, dayPct, total, totalPct } = aiBook({ autopilot: ap, pnl: pnl.data, card: card.data });
  const kill = today.data?.kill_switch;
  const open = Object.values(positions.data || {}).filter((p) => p.quantity).length;
  // When the book was last read: "as of 14:02" in session, "Market closed · last close" after; a failed re-read says so.
  const fresh = pnl.error ? { text: "Couldn't refresh", stale: true } : asOf(pnl.at);

  return (
    <Layout>
      <PageHeader title="AI" />
      <div className="mb-3">
        {(today.error && !today.data) || (pnl.error && !pnl.data) ? <ErrorLine message="Couldn't load the AI book." onRetry={() => { today.retry(); pnl.retry(); }} />
          : !today.loaded || !pnl.loaded ? (
            <>
              <Card><Skeleton rows={2} /></Card>
              {(today.slow || pnl.slow) && <StillLoading onRetry={() => { today.retry(); pnl.retry(); }} />}
            </>
          ) : (
          <Hero label="AI book" value={value}
            action={fresh && <span className={`text-[12px] tabular-nums ${fresh.stale ? 'text-[var(--warn)]' : 'text-[var(--text-muted)]'}`}>{fresh.text}</span>}
            change={<span className="flex flex-wrap gap-2">
              <DeltaChip value={day} pct={typeof dayPct === 'number' ? dayPct * 100 : undefined} suffix="today" />
              <DeltaChip value={total} pct={typeof totalPct === 'number' ? totalPct * 100 : undefined} suffix="total" />
            </span>}>
            {kill?.tripped && (
              <p role="alert" className="mt-3 rounded-[12px] px-3 py-2 text-[14px] font-medium text-[var(--loss)]"
                 style={{ background: 'color-mix(in oklab, var(--loss) 14%, var(--surface))' }}>
                Daily loss limit hit{kill.reason ? ` (${kill.reason})` : ''}: live trading stopped for today. It does not re-arm on its own.
                {positions.loaded && !positions.error && ` ${open ? `${open} position${open === 1 ? '' : 's'} still open, see Holdings.` : 'No positions open.'}`}
              </p>
            )}
            {!ap ? <div className="mt-3"><ErrorLine message="Couldn't load the autopilot status." onRetry={today.retry} /></div> : (
              <>
                <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-3">
                  <span aria-hidden="true" className={`w-2 h-2 shrink-0 rounded-full ${on ? 'bg-[var(--gain)]' : 'bg-[var(--text-muted)]'}`} />
                  <span className="min-w-0 flex-1 text-[15px] font-semibold text-[var(--text)]">
                    {ap.live ? 'Live' : 'Paper'} · Autopilot {on ? 'on' : 'off'}
                  </span>
                  {on && <StopAi compact onStopped={() => { setStopped(true); today.reload(); }} />}
                  {!on && <Link to="/settings/autopilot" className="inline-flex items-center min-h-11 text-[14px] font-semibold text-[var(--accent)]">Turn on</Link>}
                </div>
                {ap.exposure_cap ? (
                  <div className="mt-2">
                    <div className="h-1.5 rounded-full bg-[var(--surface-2)]" role="progressbar" aria-label="Deployed of the exposure cap"
                      aria-valuenow={Math.round(Math.min(1, (ap.deployed || 0) / ap.exposure_cap) * 100)} aria-valuemin={0} aria-valuemax={100}>
                      <div className="h-1.5 rounded-full bg-[var(--accent)]" style={{ width: `${Math.min(1, (ap.deployed || 0) / ap.exposure_cap) * 100}%` }} />
                    </div>
                    <div className="mt-1.5 text-[12px] tabular-nums text-[var(--text-muted)]"><span className="private">{inr(ap.deployed)} of {inr(ap.exposure_cap)}</span> cap deployed</div>
                  </div>
                ) : <div className="mt-2 text-[12px] text-[var(--text-muted)]">No exposure cap set</div>}
                {ap.lab === false && <p className="mt-2 text-[12px] text-[var(--text-muted)]">Lab off: no news entries.</p>}
              </>
            )}
          </Hero>
        )}
      </div>
      <div className="mb-3"><Tabs tabs={TABS} value={tab} onChange={setTab} label="AI sections" /></div>
      <TabPanel id={tab}>
        {tab === 'record' && <div className="mb-3"><RotationScorecard /></div>}
        {tab === 'record' && <Scoreboard board={{ ...today, data: today.data?.scoreboard }} card={card} forward={forward} capital={ap?.capital} mineValue={overview.data?.headline?.value} />}
        {tab === 'holdings' && <Positions state={positions} plan={plan.data?.plan} />}
        {tab === 'today' && <Today log={log} plan={plan} positions={positions} onAllHoldings={() => setTab('holdings')} />}
      </TabPanel>
    </Layout>
  );
};

export default Ai;
