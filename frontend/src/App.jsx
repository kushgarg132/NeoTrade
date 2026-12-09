import React, { Suspense, lazy, useEffect, useRef } from 'react';
import { Route, Link, Navigate, Outlet, useLocation, useNavigate, useNavigationType, useParams } from 'react-router-dom';
const Handbook = lazy(() => import('./pages/Handbook'));
const Backlog = lazy(() => import('./pages/Backlog'));
const LabRuns = lazy(() => import('./pages/LabRuns'));
const LabForward = lazy(() => import('./pages/LabForward'));
const LabBeta = lazy(() => import('./pages/LabBeta'));
const NewsAccuracy = lazy(() => import('./pages/NewsAccuracy'));
const Profile = lazy(() => import('./pages/Profile'));
const SettingsHome = lazy(() => import('./pages/SettingsHome'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const SAccounts = lazy(() => import('./components/settings/Accounts'));
const SGuardrails = lazy(() => import('./components/journal/GuardrailsSheet'));
const SPortfolio = lazy(() => import('./components/settings/PortfolioReview'));
const SNotifications = lazy(() => import('./components/settings/Notifications'));
const SGoal = lazy(() => import('./components/settings/Goal'));
const SModels = lazy(() => import('./components/settings/AiModel'));
const SAutopilot = lazy(() => import('./components/settings/AutopilotSheet'));
const SLab = lazy(() => import('./components/settings/Lab'));
// The five tabs: their chunks are fetched once the first screen is idle, so a tab switch never waits on one.
const TAB_PAGES = [() => import('./pages/Home'), () => import('./pages/Money'), () => import('./pages/Ideas'),
  () => import('./pages/Ai'), () => import('./pages/Market')];
const Home = lazy(TAB_PAGES[0]);
const Money = lazy(TAB_PAGES[1]);
const Ideas = lazy(TAB_PAGES[2]);
const IdeaDetail = lazy(() => import('./pages/IdeaDetail'));
const IdeasHistory = lazy(() => import('./pages/IdeasHistory'));
const Ai = lazy(TAB_PAGES[3]);
const Market = lazy(TAB_PAGES[4]);
const Stock = lazy(() => import('./pages/Stock'));
const WeeklyReport = lazy(() => import('./pages/WeeklyReport'));
const AiStrategy = lazy(() => import('./pages/AiStrategy'));
const AiActivity = lazy(() => import('./pages/AiActivity'));
const AiTrade = lazy(() => import('./pages/AiTrade'));
const RoundTrip = lazy(() => import('./pages/RoundTrip'));
const IndexPage = lazy(() => import('./pages/IndexPage'));
const SectorPage = lazy(() => import('./pages/SectorPage'));
const NewsItem = lazy(() => import('./pages/NewsItem'));
import Login from './pages/Login';
import RequireAuth, { AuthLoading } from './components/RequireAuth';
import Layout from './components/Layout';
import ErrorBoundary from './components/ErrorBoundary';
import ChatWidget from './components/ChatWidget';
import PageHeader from './components/ui/PageHeader';
import Empty from './components/ui/Empty';
import Button from './components/ui/Button';
import { useAuth } from './context/AuthContext';
import { stream } from './lib/ws';
import RequireAdmin from './components/system/RequireAdmin';
import { MOVED, LAB_PAGES, movedTarget, brokerReturnTarget } from './utils/routes.js';

const NotFound = () => (
  <Layout>
    <PageHeader title="Not found" />
    <Empty
      title="No such page"
      body="The address does not match anything here."
      action={(
        <div className="flex flex-wrap justify-center gap-2">
          <Link to="/"><Button>Today</Button></Link>
          <Link to="/market"><Button variant="secondary">Market</Button></Link>
          <Button variant="secondary" onClick={() => window.dispatchEvent(new Event('search:open'))}>Search</Button>
        </div>
      )}
    />
  </Layout>
);

/** A page that moved: same query string, new path. */
const Moved = ({ from, to }) => {
  const { search } = useLocation();
  return <Navigate to={movedTarget(from, to, search)} replace />;
};

/** /mine/stock/:symbol and /research/stock/:symbol are now /stock/:symbol. */
const StockMoved = () => {
  const { symbol } = useParams();
  const { search } = useLocation();
  return <Navigate to={`/stock/${encodeURIComponent(symbol)}${search}`} replace />;
};

const LAB = {
  runs: <LabRuns />,
  forward: <LabForward />, news: <NewsAccuracy />, handbook: <Handbook />, backlog: <Backlog />, beta: <LabBeta />,
};

// A public page waits for the session check too, so a signed-in reader never sees the guest view first.
// Two boundaries, not one: Layout's own (components/Layout.jsx) catches a crash in what a page renders,
// keeping the shell alive; this outer one catches a crash in a page's own hooks before Layout mounts.
const Open = ({ children }) => {
  const { loading } = useAuth();
  return loading ? <AuthLoading /> : (
    <ErrorBoundary>
      <Suspense fallback={null}>{children}</Suspense>
    </ErrorBoundary>
  );
};
const open = (element) => <Open>{element}</Open>;
// Signed out, a gated page shows the sign-in card in place (copy: title/body).
const gated = (element, copy) => <RequireAuth {...copy}>{open(element)}</RequireAuth>;
const MONEY = { title: 'Your money', body: 'Connect a broker to see holdings, P&L and your trade journal.' };
const AI = { title: 'The AI account', body: 'See what the AI account trades on paper.' };
/** Renders C with isAdmin from the session (route elements are static, so they cannot close over user). */
const WithAdmin = ({ C }) => React.createElement(C, { isAdmin: useAuth().user?.role === 'admin' });

/** The app shell: session side effects, the current route, and the one assistant. */
const App = () => {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  const navigationType = useNavigationType();
  const navigate = useNavigate();

  // A broker login that came back to some other page goes on to Accounts, which submits its code.
  useEffect(() => {
    const to = user && brokerReturnTarget(pathname, search);
    if (to) navigate(to, { replace: true });
  }, [user, pathname, search, navigate]);

  // A tapped link opens the next page at its top, not at the scroll offset
  // the last page was left at. Back/forward (POP) keeps the browser's own
  // restoration. Keyed on the path only: a tab or filter change (?tab=,
  // ?book=) stays where the reader is.
  // navigationType is not the trigger: a tab switch is a REPLACE on the same path.
  const scrolledPath = useRef(pathname);
  useEffect(() => {
    if (scrolledPath.current === pathname) return;
    scrolledPath.current = pathname;
    if (navigationType !== 'POP') window.scrollTo(0, 0);
  }, [pathname, navigationType]);

  useEffect(() => {
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1500));
    const id = idle(() => TAB_PAGES.forEach((load) => load().catch(() => {})));
    return () => (window.cancelIdleCallback || clearTimeout)(id);
  }, []);

  // One socket for the whole session, opened once signed in and closed on the
  // way out so a logged-out tab never holds an authenticated connection.
  useEffect(() => {
    if (user) {
      stream.connect();
      return () => stream.disconnect();
    }
    return undefined;
  }, [user]);

  return (
    <>
    <Outlet />
    {/* One assistant for the whole session, so its conversation survives navigation; guests get the sign-in card in it. */}
    <ChatWidget />
    </>
  );
};

export default App;

/**
 * Every page, as data routes under the App shell (main.jsx builds the router from these).
 * Data routes, not a nested Routes block, so <Link viewTransition> really runs a view transition.
 */
// eslint-disable-next-line react-refresh/only-export-components -- main.jsx reads the routes once at startup
export const appRoutes = (
  <>
    <Route path="/login" element={<Login />} />
    <Route path="/" element={open(<Home />)} />
    <Route path="/money" element={gated(<Money />, MONEY)} />
    <Route path="/ideas" element={gated(<RequireAdmin><Ideas /></RequireAdmin>)} />
    <Route path="/ideas/history" element={gated(<RequireAdmin><IdeasHistory /></RequireAdmin>)} />
    <Route path="/ideas/:id" element={gated(<RequireAdmin><IdeaDetail /></RequireAdmin>)} />
    <Route path="/ai" element={gated(<Ai />, AI)} />
    <Route path="/market" element={open(<Market />)} />
    <Route path="/stock/:symbol" element={open(<Stock />)} />
    <Route path="/ai/activity" element={gated(<AiActivity />, AI)} />
    <Route path="/ai/strategy/:name" element={gated(<AiStrategy />, AI)} />
    <Route path="/ai/trade/:id" element={gated(<AiTrade />, AI)} />
    <Route path="/money/trade/:id" element={gated(<RoundTrip />, MONEY)} />
    <Route path="/market/index/:ticker" element={open(<IndexPage />)} />
    <Route path="/market/sector/:name" element={open(<SectorPage />)} />
    <Route path="/news/:id" element={open(<NewsItem />)} />
    <Route path="/reports/weekly" element={gated(<WeeklyReport />)} />
    <Route path="/settings" element={gated(<SettingsHome />)} />
    <Route path="/settings/brokers" element={gated(<SettingsPage title="Brokers"><SAccounts /></SettingsPage>)} />
    <Route path="/settings/guardrails" element={gated(<SettingsPage title="Guardrails"><SGuardrails /></SettingsPage>)} />
    <Route path="/settings/portfolio" element={gated(<SettingsPage title="Portfolio review"><WithAdmin C={SPortfolio} /></SettingsPage>)} />
    <Route path="/settings/notifications" element={gated(<SettingsPage title="Notifications"><SNotifications /></SettingsPage>)} />
    <Route path="/settings/goal" element={gated(<SettingsPage title="Goal"><SGoal /></SettingsPage>)} />
    <Route path="/settings/ai" element={gated(<SettingsPage title="AI model"><WithAdmin C={SModels} /></SettingsPage>)} />
    <Route path="/settings/autopilot" element={gated(<RequireAdmin><SettingsPage title="Autopilot"><SAutopilot /></SettingsPage></RequireAdmin>)} />
    <Route path="/settings/lab" element={gated(<RequireAdmin><SettingsPage title="Lab"><SLab /></SettingsPage></RequireAdmin>)} />
    <Route path="/profile" element={gated(<Profile />)} />
    {/* Lab: frozen and experimental features, admin only, inside Settings */}
    {LAB_PAGES.map((page) => (
      <Route key={page} path={`/settings/lab/${page}`} element={gated(<RequireAdmin>{LAB[page]}</RequireAdmin>)} />
    ))}
    {/* Old links and bookmarks follow the move in one hop, query string included. */}
    <Route path="/mine/stock/:symbol" element={<StockMoved />} />
    <Route path="/research/stock/:symbol" element={<StockMoved />} />
    {MOVED.map(([from, to]) => <Route key={from} path={from} element={<Moved from={from} to={to} />} />)}
    <Route path="*" element={open(<NotFound />)} />
  </>
);
