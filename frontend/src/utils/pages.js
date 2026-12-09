import { MAIN_TABS } from '../components/layout/tabs.js';

const ADMIN_ONLY = new Set(['/ideas', '/settings/autopilot', '/settings/lab']);

/** Where a search can jump: the main tabs plus the pages behind them (routes in App.jsx). */
export const PAGES = [
  ...MAIN_TABS.map((t) => ({ label: t.label, path: t.path, keywords: [] })),
  { label: 'Brokers', path: '/settings/brokers', keywords: ['accounts', 'kite', 'upstox', 'angel'] },
  { label: 'Guardrails', path: '/settings/guardrails', keywords: ['limits', 'kill switch', 'risk'] },
  { label: 'Portfolio review', path: '/settings/portfolio', keywords: ['settings'] },
  { label: 'Notifications', path: '/settings/notifications', keywords: ['alerts', 'push'] },
  { label: 'Goal', path: '/settings/goal', keywords: ['target'] },
  { label: 'AI model', path: '/settings/ai', keywords: ['llm', 'models'] },
  { label: 'Autopilot', path: '/settings/autopilot', keywords: ['rotation'] },
  { label: 'Lab', path: '/settings/lab', keywords: ['backlog'] },
  { label: 'Tax', path: '/money?tab=tax', keywords: ['gains', 'capital'] },
  { label: 'Journal', path: '/money?tab=journal', keywords: ['trades', 'findings'] },
  { label: 'Holdings', path: '/money?tab=holdings', keywords: ['positions'] },
  { label: 'AI activity', path: '/ai/activity', keywords: ['log'] },
  { label: 'Weekly report', path: '/reports/weekly', keywords: ['review'] },
  { label: 'Profile', path: '/profile', keywords: ['account', 'settings'] },
];

export const matchPages = (q, isAdmin) => {
  const term = (q || '').trim().toLowerCase();
  if (!term) return [];
  return PAGES
    .filter((p) => isAdmin || !ADMIN_ONLY.has(p.path))
    .filter((p) => [p.label, ...p.keywords].some((s) => s.toLowerCase().includes(term)))
    .slice(0, 5);
};
