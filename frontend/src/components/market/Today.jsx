import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Line, LineChart, ResponsiveContainer, YAxis } from 'recharts';
import api, { endpoints } from '../../utils/api';
import Card from '../ui/Card';
import Skeleton from '../ui/Skeleton';
import ErrorLine from '../ui/ErrorLine';
import Empty from '../ui/Empty';
import Button from '../ui/Button';
import Badge from '../ui/Badge';
import ListRow from '../ui/ListRow';
import Hero from '../ui/Hero';
import DeltaChip from '../ui/DeltaChip';
import { pct, points, tone } from '../ui/format';
import { toneText } from '../ui/tone';
import { AiMarkdown } from '../ai/AiSummary';
import useStored from '../../hooks/useStored';
import useSection from '../../hooks/useSection';
import { breadthWord, isClosed } from '../../utils/market';
import { Sparkles } from 'lucide-react';
import { asOf, formatClock, formatDateTime } from '../../utils/formatters';
import { stockPath } from '../../utils/stocks';
import { indexPath, breadthPath } from '../../utils/routes';
import { useAuth } from '../../context/AuthContext';

const REGIME = {
  risk_off: { label: 'Risk off', kind: 'alert' },
  risk_on: { label: 'Risk on', kind: 'proven' },
  neutral: { label: 'Neutral', kind: 'neutral' },
};
const TILES = ['^NSEBANK', '^BSESN'];

const loadIndices = () => api.get(endpoints.marketIndices).then((r) => r.data);
const loadToday = () => api.get(endpoints.today).then((r) => r.data.backdrop || {});
const loadScan = () => api.get(endpoints.marketScan).then((r) => r.data);
const num = (v) => Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 });
const refresh = (retry) => <Button variant="secondary" onClick={retry}>Refresh</Button>;
const closed = isClosed;

const Story = () => {
  const { data, status, retry } = useStored(endpoints.marketBrief);
  const [open, setOpen] = useState(false);
  const shown = REGIME[data?.regime];

  // Regime, the AI mark and when it was written share the title row: the body starts with the story.
  const written = data?.as_of && (new Date(data.as_of).toDateString() === new Date().toDateString() ? formatClock(data.as_of) : formatDateTime(data.as_of));
  const head = (
    <span className="flex shrink-0 items-center gap-2">
      {status === 'ok' && shown && <Badge kind={shown.kind}>{shown.label}</Badge>}
      <span className="inline-flex items-center gap-1 whitespace-nowrap text-[12px] font-medium text-[var(--text-muted)]">
        <Sparkles className="w-3.5 h-3.5 shrink-0 text-[var(--accent)]" aria-hidden="true" />
        {status === 'ok' && written ? <span aria-label={`AI summary, written ${written}`}>AI · {written}</span> : 'AI summary'}
      </span>
    </span>
  );
  return (
    <Card title={closed() ? 'Market · last session' : 'Market today'} action={head}>
      {status === 'loading' ? <Skeleton rows={3} />
        : status === 'error' ? <ErrorLine message="Could not load the market brief." onRetry={retry} />
        : status === 'empty' ? <Empty title="No brief yet" body="The market brief appears once the news desk has written one." action={refresh(retry)} />
        : (
          <div className="space-y-2">
            <AiMarkdown text={data.text} collapse={false} title="Market today" ask={open} previewClass={open ? undefined : 'line-clamp-3'} />
            {data.text.length > 140 && (
              <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
                className="min-h-11 rounded-[8px] text-[14px] font-semibold text-[var(--accent)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
                {open ? 'Show less' : 'Read more'}
              </button>
            )}
          </div>
        )}
    </Card>
  );
};

/** Intraday sparkline; renders nothing without 2+ points so the tile stays fine without it. */
const Spark = ({ ticker, up }) => {
  const [line, setLine] = useState([]);
  useEffect(() => {
    let live = true;
    api.get(endpoints.marketIndexIntraday(ticker)).then((r) => live && setLine(r.data || [])).catch(() => live && setLine([]));
    return () => { live = false; };
  }, [ticker]);
  if (line.length < 2) return null;
  return (
    <div className="mt-1 h-6" aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={line}>
          <YAxis hide domain={['dataMin', 'dataMax']} />
          <Line type="monotone" dataKey="close" dot={false} isAnimationActive={false} strokeWidth={1.5} stroke={up ? 'var(--gain)' : 'var(--loss)'} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
};

const IndexTile = ({ i }) => (
  <Link to={indexPath(i.symbol)} aria-label={`${i.name}, ${num(i.value)}, ${pct(i.percent / 100, { sign: true })}`} className="tap block min-h-[88px] rounded-[20px] border border-[var(--border)] bg-[var(--surface)] p-3 hover:bg-[var(--surface-2)] active:bg-[var(--surface-2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
    <div className="break-words [overflow-wrap:anywhere] text-[13px] font-medium text-[var(--text-muted)]">{i.name}</div>
    <div className="mt-1 text-[17px] font-bold tabular-nums text-[var(--text)]">{num(i.value)}</div>
    <div className={`text-[13px] font-semibold tabular-nums ${toneText(tone(i.percent))}`}>{pct(i.percent / 100, { sign: true })}</div>
    <Spark ticker={i.symbol} up={!(i.percent < 0)} />
  </Link>
);

const Indices = ({ data, error, retry }) => {
  const tiles = (data || []).filter((i) => TILES.includes(i.symbol));
  const more = (data || []).filter((i) => !TILES.includes(i.symbol));
  return (
    <Card title="Indices">
      {error ? <ErrorLine message="Could not load the indices." onRetry={retry} />
        : !data ? <Skeleton rows={4} />
        : !data.length ? <Empty title="No index quotes yet" body="They appear once the market feed is up." action={refresh(retry)} />
        : (
          <>
            <div className="grid grid-cols-2 gap-2 min-[420px]:grid-cols-3">{tiles.map((i) => <IndexTile key={i.symbol} i={i} />)}</div>
            {more.length > 0 && (
              <details className="mt-2">
                <summary className="flex min-h-11 cursor-pointer items-center rounded-[8px] text-[14px] font-semibold text-[var(--accent)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">More indices</summary>
                {more.map((i) => (
                  <ListRow privateValue={false} key={i.symbol} dense title={i.name} to={indexPath(i.symbol)}
                    right={<><span className="text-[var(--text)]">{num(i.value)}</span>{'  '}{pct(i.percent / 100, { sign: true })}</>} rightTone={tone(i.percent)} />
                ))}
              </details>
            )}
          </>
        )}
    </Card>
  );
};

const IndexChips = ({ label, region, rows }) => rows.length > 0 && (
  <div>
    <h3 className="mb-1 text-[13px] font-medium text-[var(--text-muted)]">{label}</h3>
    <div role="region" aria-label={region} tabIndex={0} className="edge-fade -mx-1 flex gap-2 overflow-x-auto rounded-[8px] px-1 pb-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
      {rows.map((i) => (
        <Link key={i.symbol} to={indexPath(i.symbol)} aria-label={`${i.name}: open its page`}
              className="tap shrink-0 rounded-[14px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2 hover:bg-[var(--surface-2)]">
          <span className="block whitespace-nowrap text-[12px] text-[var(--text-muted)]">{i.name.replace(/^NIFTY (?=[A-Z])/, '')}</span>
          <span className={`block text-[15px] font-semibold tabular-nums ${toneText(tone(i.percent))}`}>{pct(i.percent / 100, { sign: true })}</span>
        </Link>
      ))}
    </div>
  </div>
);

/** The other NSE indices as two scrolling rows, sectors biggest gain first; a row that did not load stays away. */
const MoreIndices = () => {
  const { data } = useStored(endpoints.marketIndicesMore);
  if (!data?.broad?.length && !data?.sectors?.length) return null;
  return (
    <Card title="NSE indices">
      <div className="space-y-3">
        <IndexChips label="Broad market" region="Broad market indices" rows={data.broad} />
        <IndexChips label="Sectors" region="Sector indices" rows={[...data.sectors].sort((a, b) => b.percent - a.percent)} />
      </div>
    </Card>
  );
};

/** Advancing / declining / flat share of the Nifty 200, as one bar. Counts print beside it. */
const BreadthBar = ({ b }) => {
  const flat = Math.max(0, b.n - b.up - b.down);
  const w = (k) => `${(k / b.n) * 100}%`;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 tabular-nums text-[15px] font-semibold">
        <span className="text-[var(--gain)]">+{b.up} up</span>
        <span className="text-[13px] font-medium text-[var(--text-muted)]">{flat} flat</span>
        <span className="text-[var(--loss)]">-{b.down} down</span>
      </div>
      <div className="mt-2 flex h-3 overflow-hidden rounded-full bg-[var(--heat-0)]" role="img" aria-label={`${b.up} advancing, ${b.down} declining, ${flat} unchanged of ${b.n}`}>
        <div style={{ width: w(b.up), background: 'var(--heat-pos-3)' }} />
        <div style={{ width: w(flat) }} />
        <div style={{ width: w(b.down), background: 'var(--heat-neg-3)' }} />
      </div>
    </div>
  );
};

const MoverRows = ({ rows }) => rows.map((m) => (
  <ListRow privateValue={false} key={m.symbol} dense symbol={m.symbol} to={stockPath(m.symbol)}
    title={<span className="inline-flex items-center gap-1.5">{m.symbol}{m.news && <span role="img" aria-label="Has news today" className="inline-block size-2 shrink-0 rounded-full bg-[var(--accent)]" />}</span>}
    sub={m.sector}
    right={<><span className="text-[var(--text)]">{num(m.price)}</span>{'  '}<span className={toneText(tone(m.change_pct))}>{pct(m.change_pct / 100, { sign: true })}</span></>} />
));

const MoverList = ({ rows, none }) => (rows.length ? <MoverRows rows={rows.slice(0, 5)} /> : <p className="py-2 text-[14px] text-[var(--text-muted)]">{none}</p>);

/** One GET /market/scan feeds Breadth and Movers. */
const Scan = () => {
  const [{ data, error }, retry] = useSection(loadScan, { liveMs: 60_000 });
  const [side, setSide] = useState('gainers');
  const wrap = (title, body) => <Card title={title}>{body}</Card>;
  const bTitle = closed() ? 'Breadth · Nifty 200 · last session' : 'Breadth · Nifty 200';
  const mTitle = closed() ? 'Movers · last session' : 'Movers today';
  if (error) return (<>{wrap(bTitle, <ErrorLine message="Could not load the market breadth." onRetry={retry} />)}{wrap(mTitle, <ErrorLine message="Could not load the movers." onRetry={retry} />)}</>);
  if (!data) return (<>{wrap(bTitle, <Skeleton rows={3} />)}{wrap(mTitle, <Skeleton rows={4} />)}</>);
  if (!data.breadth?.n) return (<>{wrap(bTitle, <Empty title="No quotes yet" body="Breadth fills in once the market feed has prices." action={refresh(retry)} />)}{wrap(mTitle, <Empty title="No movers yet" body="Movers fill in once the market feed has prices." action={refresh(retry)} />)}</>);
  const word = breadthWord(data.breadth);
  return (
    <>
      <Card title={bTitle} to={breadthPath()}>
        {word && <p className="mb-2 text-[17px] font-bold text-[var(--text)]">{word}</p>}
        <BreadthBar b={data.breadth} />
      </Card>
      <Card title={mTitle}>
        <div role="group" aria-label="Movers" className="mb-2 flex gap-1 rounded-[12px] bg-[var(--surface-2)] p-1 sm:hidden">
          {[['gainers', 'Gainers'], ['losers', 'Losers']].map(([id, label]) => (
            <button key={id} type="button" aria-pressed={side === id} onClick={() => setSide(id)}
              className={`min-h-11 flex-1 rounded-[8px] text-[14px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${side === id ? 'bg-[var(--surface)] text-[var(--text)] shadow-sm' : 'text-[var(--text-muted)]'}`}>{label}</button>
          ))}
        </div>
        <div key={side} className="panel-in sm:grid sm:grid-cols-2 sm:gap-4">
          <div className={side === 'gainers' ? '' : 'hidden sm:block'}>
            <h3 className="hidden text-[13px] font-semibold text-[var(--gain)] sm:block">Gainers</h3>
            <MoverList rows={data.gainers || []} none={`No stock is up ${closed() ? 'in the last session' : 'today'}.`} />
          </div>
          <div className={side === 'losers' ? '' : 'hidden sm:block'}>
            <h3 className="hidden text-[13px] font-semibold text-[var(--loss)] sm:block">Losers</h3>
            <MoverList rows={data.losers || []} none={`No stock is down ${closed() ? 'in the last session' : 'today'}.`} />
          </div>
        </div>
      </Card>
    </>
  );
};

const Events = () => {
  const [{ data, error }, retry] = useSection(loadToday);
  const events = (data?.events || []).slice(0, 5);
  if (data && !events.length) return null; // hidden when empty
  return (
    <Card title={closed() ? 'Events · last session' : 'Events today'}>
      {error ? <ErrorLine message="Could not load today's events." onRetry={retry} />
        : !data ? <Skeleton rows={3} />
        : events.map((e) => (
          <div key={`${e.at}-${e.title}`} className="py-1.5 text-[14px]">
            <div className="text-[var(--text)]">{e.country} {e.title}</div>
            <div className="text-[13px] text-[var(--text-muted)]">{formatDateTime(e.at)}{e.forecast ? ` · forecast ${e.forecast}` : ''}</div>
          </div>
        ))}
    </Card>
  );
};

const Today = () => {
  const { user } = useAuth(); // events come from the signed-in /today backdrop
  const [{ data, error }, retry] = useSection(loadIndices, { liveMs: 60_000 });
  const nifty = (data || []).find((i) => i.symbol === '^NSEI'); // no row (feed gap): no Hero
  // The one status line for the page; it replaces the per-card freshness lines.
  const status = asOf(Math.max(0, ...(data || []).map((r) => (typeof r.at === 'number' ? r.at : 0))) || null);
  return (
    <div className="space-y-3">
      {/* The freshness line rides in the hero's label row; it stands alone only when there is no NIFTY row. */}
      {status && !nifty && <p className={`text-[13px] ${status.stale ? 'text-[var(--warn)]' : 'text-[var(--text-muted)]'}`}>{status.text}</p>}
      {nifty && <Hero to={indexPath('^NSEI')}
        label={<span className="flex items-center justify-between gap-3">NIFTY 50{status && <span className={`tabular-nums ${status.stale ? 'text-[var(--warn)]' : ''}`}>{status.text}</span>}</span>}
        value={nifty.value} format={points} privateValue={false}
        change={<DeltaChip value={nifty.change} pct={nifty.percent} format={points} privateValue={false} />} />}
      <Story />
      <Indices data={data} error={error} retry={retry} />
      <MoreIndices />
      <Scan />
      {user && <Events />}
    </div>
  );
};

export default Today;
