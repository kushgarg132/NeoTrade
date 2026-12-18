import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { indexPath, newsPath } from '../utils/routes';
import { Bot, ChevronRight } from 'lucide-react';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Skeleton from '../components/ui/Skeleton';
import Card from '../components/ui/Card';
import ErrorLine from '../components/ui/ErrorLine';
import Badge from '../components/ui/Badge';
import HeroRow from '../components/home/HeroRow';
import TodayCard from '../components/home/TodayCard';
import GoalTile from '../components/home/GoalTile';
import WeeklyLink from '../components/home/WeeklyLink';
import SinceCard from '../components/home/SinceCard';
import NeedsYou from '../components/home/NeedsYou';
import StopAi from '../components/ai/StopAi';
import { pct, tone } from '../components/ui/format';
import { toneText } from '../components/ui/tone';
import SetupChecklist from '../components/home/SetupChecklist';
import { GoogleButton } from '../components/SignInCard';
import StillLoading from '../components/ui/StillLoading';
import { useLoad } from '../utils/useLoad';
import ListRow from '../components/ui/ListRow';
import { AiMarkdown } from '../components/ai/AiSummary';
import useStored from '../hooks/useStored';
import { sourceName } from '../utils/newsItem';
import api, { endpoints } from '../utils/api';
import { useReconnect, useRefetchOn } from '../hooks/useStream';
import useLivePoll from '../hooks/useLivePoll';
import { useAuth } from '../context/AuthContext';
import { useNeedCount } from '../hooks/useNeedCount';
import { aiBook } from '../utils/ai';
import { tileHeadlines, phaseLabel, briefKind, todayTitle, nextOpenLabel } from '../utils/home';
import { REFRESH_FAILED, formatTimeAgo } from '../utils/formatters';

/** The indices as a row of chips, each opening its page. */
const IndexStrip = ({ rows }) => rows.length > 0 && (
  <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
    {rows.map((r) => (
      <Link key={r.name} to={r.symbol ? indexPath(r.symbol) : '/market'} aria-label={`${r.name}: open its page`}
            className="tap shrink-0 rounded-[14px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2 hover:bg-[var(--surface-2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
        <span className="block text-[12px] text-[var(--text-muted)] whitespace-nowrap">{r.name}</span>
        <span className={`block text-[15px] font-semibold tabular-nums ${toneText(tone(r.percent))}`}>{pct(r.percent / 100, { sign: true })}</span>
      </Link>
    ))}
  </div>
);

/** Signed out: public market reads only (indices, the brief, five headlines) and one sign-in card. No socket. */
const GuestHome = () => {
  const brief = useStored(endpoints.marketBrief);
  const [indices, setIndices] = useState(null);
  const [news, setNews] = useState(null);
  useEffect(() => {
    api.get(endpoints.marketIndices).then((r) => setIndices(r.data)).catch(() => setIndices([]));
    api.get(endpoints.newsFeed, { params: { limit: 5 } }).then((r) => setNews(r.data.items || [])).catch(() => setNews([]));
  }, []);
  return (
    <Layout>
      <PageHeader title="Market today" />
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[20px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3">
          <p className="min-w-0 flex-1 text-[14px] text-[var(--text)]">Sign in to see your holdings and P&amp;L. Not investment advice.</p>
          <GoogleButton />
        </div>
        {indices ? <IndexStrip rows={Array.isArray(indices) ? indices : []} /> : <Skeleton rows={1} />}
        <Card title="Market today">
          {brief.status === 'loading' ? <Skeleton rows={3} />
            : brief.status === 'ok' ? <AiMarkdown text={brief.data.text} collapse={false} title="Market brief" />
            : <p className="text-[14px] text-[var(--text-muted)]">No market brief yet.</p>}
        </Card>
        <Card title="News" action={<Link to="/market?tab=news" className="-my-2.5 inline-flex min-h-11 items-center text-[14px] font-semibold text-[var(--accent)]">All news</Link>}>
          {!news ? <Skeleton rows={5} />
            : !news.length ? <p className="text-[14px] text-[var(--text-muted)]">No news yet.</p>
            : news.map((n) => (
              <ListRow privateValue={false} key={n.id} dense title={n.title} to={newsPath(n.id)}
                sub={[sourceName(n.source), formatTimeAgo(n.published_at)].filter(Boolean).join(' · ')} />
            ))}
        </Card>
      </div>
    </Layout>
  );
};

// Home: a hub. One call each for today, the account overview and the indices.
// A failing call keeps its tile's last figure and marks it "Couldn't refresh".
const MemberHome = () => {
  const [overview, setOverview] = useState(null);
  const [indices, setIndices] = useState(null);
  const [pnl, setPnl] = useState(null);
  const [card, setCard] = useState(null);
  const [day, setDay] = useState(undefined); // undefined until the AI day summary has answered (null = none)
  const [failed, setFailed] = useState({}); // tile -> its last refresh failed
  const [stopped, setStopped] = useState(false); // Stop AI tapped here: hide Stop before /today re-reads
  const need = useNeedCount();
  const isAdmin = useAuth().user?.role === 'admin';
  const reloadNeed = need.reload;

  const fetchToday = useCallback(() => api.get(endpoints.today).then((r) => r.data), []);
  const todayLoad = useLoad(fetchToday);
  const today = todayLoad.data;
  const reloadToday = todayLoad.reload;

  const first = useRef(true);
  const load = useCallback(() => {
    const track = (tile, request, set) => request
      .then((r) => { set(r.data); setFailed((f) => ({ ...f, [tile]: false })); })
      .catch(() => setFailed((f) => ({ ...f, [tile]: true })));
    if (!first.current) reloadToday(); // useLoad's own effect already fetched on mount
    first.current = false;
    track('money', api.get(endpoints.mine.overview), setOverview);
    track('ai', api.get(endpoints.analytics.pnl('paper')), setPnl);
    track('ai', api.get(endpoints.analytics.scorecard('paper')), setCard);
    track('market', api.get(endpoints.marketIndices), setIndices);
    api.get(endpoints.summaries.day).then((r) => setDay(r.data.summary ?? null)).catch(() => setDay((d) => d ?? null)); // the digest stands in
    reloadNeed();
  }, [reloadNeed, reloadToday]);
  useEffect(() => { load(); }, [load]);
  useLivePoll(load, 60_000, { always: true });
  // The account hero re-reads every 10 s while NSE trades (the server's pulse is shared for 10 s).
  useLivePoll(() => api.get(endpoints.mine.overview, { cache: false }).then((r) => setOverview(r.data)).catch(() => {}), 10_000);
  useReconnect(load);
  // A fill, a new idea or a fresh holdings snapshot shows now, not at the next poll.
  useRefetchOn(['trades', 'autopilot', 'portfolio', 'guardrails'], load);

  const body = () => {
    if (!today) {
      // Failure or a slow load replaces the cards only; the title and the index strip (own fetch) stay.
      return (
        <div className="space-y-5">
          {todayLoad.error ? <ErrorLine message="Couldn't load today." onRetry={reloadToday} />
            : todayLoad.slow ? <StillLoading onRetry={reloadToday} /> : <Skeleton rows={4} />}
          <IndexStrip rows={Array.isArray(indices) ? indices : []} />
        </div>
      );
    }
    const h = tileHeadlines(today, overview, indices, need.loaded ? need : null, aiBook({ autopilot: today.autopilot, pnl, card }));
    const meta = (tile, m) => (failed[tile] || (tile === 'ideas' && need.error) ? REFRESH_FAILED : m);
    const rows = Array.isArray(indices) ? indices : [];
    const nifty = rows.find((r) => r.name === 'NIFTY 50');
    const kind = briefKind(today.phase);
    const headline = overview?.headline || today.pulse;
    const opens = today.phase !== 'session' && nextOpenLabel(today.next_open);
    const aiOn = !!today.autopilot?.enabled && !stopped;
    return (
      <div className="space-y-5">
        {/* Kill switch, live armed and expired logins are the shell's status strip (Layout), on every page. */}
        {/* While NSE trades the header's "Open" already says it; the line earns its row only when it adds the next open. */}
        {today.phase !== 'session' && (
          <p className="flex items-center gap-2 min-h-8 text-[14px] font-medium text-[var(--text-muted)]">
            <span aria-hidden="true" className="w-2 h-2 rounded-full bg-[var(--text-muted)]" />
            {phaseLabel(today.phase)}{opens && ` · ${opens}`}
          </p>
        )}
        <HeroRow ap={today.autopilot} aiPnl={pnl} aiCard={card} aiFailed={failed.ai} headline={headline} nifty={nifty} phase={today.phase} failed={failed.money} onRetry={load} meta={meta('money', h.money.meta)}>
          <GoalTile compact />
        </HeroRow>
        <div className="space-y-5 lg:grid lg:grid-cols-2 lg:gap-6 lg:space-y-0 lg:items-start">
          <div className="space-y-5">
        <SetupChecklist setup={today.setup} />
        <NeedsYou need={need} isAdmin={isAdmin} onDone={load} />
        {/* The third glance question, "is anything running I should stop?", answered next to the first two. */}
        <section aria-label="AI account" className="flex flex-wrap items-center gap-3 rounded-[20px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3">
          <Link to="/ai" className="tap flex min-h-11 min-w-0 flex-1 items-center gap-3 rounded-[12px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
            <Bot className="w-5 h-5 shrink-0 text-[var(--accent)]" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-[15px] font-semibold text-[var(--text)]">
                AI account <Badge kind={today.autopilot?.live ? 'live' : 'paper'}>{today.autopilot?.live ? 'Live' : 'Paper'}</Badge>
              </div>
              <div className="text-[13px] tabular-nums text-[var(--text-muted)] break-words [overflow-wrap:anywhere]">
                {today.autopilot ? `Autopilot ${aiOn ? 'on' : 'off'}` : 'Autopilot unknown'}
                {h.ai.value !== '—' && <> · <span className="private">{h.ai.value}</span> · <span className={toneText(h.ai.subTone)}>{h.ai.sub}</span></>}
                {failed.ai && ` · ${REFRESH_FAILED.text}`}
              </div>
            </div>
            {!aiOn && <ChevronRight className="w-4 h-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />}
          </Link>
          {aiOn && <StopAi compact onStopped={() => { setStopped(true); load(); }} />}
        </section>
          </div>
          <div className="space-y-5">
        {/* Its moves and lines come from three answers; drawn once they are all in, not swapped a second later. */}
        {day !== undefined && (overview || failed.money)
          ? <TodayCard moves={headline?.news_moves} kind={kind} text={kind ? today[kind] : undefined} summary={day} />
          : <Card title={todayTitle(kind)}><Skeleton rows={3} /></Card>}
        <SinceCard changes={today.changes} headline={headline} phase={today.phase} />
        <IndexStrip rows={rows} />
        <WeeklyLink />
          </div>
        </div>
      </div>
    );
  };

  return (
    <Layout>
      <PageHeader title="Today" />
      {body()}
    </Layout>
  );
};

const Home = () => (useAuth().user ? <MemberHome /> : <GuestHome />);

export default Home;
