// Tiny toast store: module-level list + listeners, read by components/ui/Toaster.
const MAX = 3;
let items = [];
let nextId = 1;
const listeners = new Set();
const emit = () => listeners.forEach((fn) => fn(items));

export const list = () => items;
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

export function dismiss(id) {
  items = items.filter((t) => t.id !== id);
  emit();
}

export function notify(text, { tone = 'neutral', ms = 4000 } = {}) {
  const id = nextId++;
  items = [...items, { id, text, tone }].slice(-MAX);
  emit();
  setTimeout(() => dismiss(id), ms);
  return id;
}

export const saveFailed = (what) => notify(`Couldn't save ${what}. Try again.`, { tone: 'loss' });
