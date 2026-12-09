import { useCallback, useEffect, useState } from 'react';

// Keys: 'nt_delta' ('inr'|'pct'), 'nt_range' ('1M'|'6M'|'1Y'|'All').
const listeners = new Set();

export const getPref = (key, fallback) => {
  try {
    const v = globalThis.localStorage?.getItem(key);
    return v === null || v === undefined ? fallback : JSON.parse(v);
  } catch { return fallback; }
};

export const setPref = (key, value) => {
  try { globalThis.localStorage?.setItem(key, JSON.stringify(value)); } catch { /* private mode: keep in-memory only */ }
  listeners.forEach((l) => l(key));
};

export const usePref = (key, fallback) => {
  const [v, setV] = useState(() => getPref(key, fallback));
  useEffect(() => {
    const l = (k) => { if (k === key) setV(getPref(key, fallback)); };
    listeners.add(l);
    return () => { listeners.delete(l); };
  }, [key, fallback]);
  return [v, useCallback((x) => setPref(key, x), [key])];
};
