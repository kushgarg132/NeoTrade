// Direction of the last navigation, for CSS page transitions: html[data-nav="push|back|tab"].
const TABS = new Set(['/', '/money', '/ideas', '/ai', '/market']);
const path = (p) => (p.split(/[?#]/)[0].replace(/\/+$/, '') || '/');
const depth = (p) => path(p).split('/').filter(Boolean).length;

export const navFor = (from, to) => {
  if (TABS.has(path(from)) && TABS.has(path(to))) return 'tab';
  return depth(to) < depth(from) ? 'back' : 'push';
};

export const markNav = (dir) => {
  if (typeof document !== 'undefined') document.documentElement.dataset.nav = dir;
};

if (typeof window !== 'undefined') window.addEventListener('popstate', () => markNav('back'));
