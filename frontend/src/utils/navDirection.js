// Direction of the last navigation, for CSS page transitions: html[data-nav="push|back|tab"].
export const markNav = (dir) => {
  if (typeof document !== 'undefined') document.documentElement.dataset.nav = dir;
};

if (typeof window !== 'undefined') window.addEventListener('popstate', () => markNav('back'));
