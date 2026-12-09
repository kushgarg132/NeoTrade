import { useCallback, useEffect, useState } from 'react';

/** Reject with Error('timeout') if the promise has not settled within ms. */
export const withTimeout = (promise, ms) => new Promise((resolve, reject) => {
  const t = setTimeout(() => reject(new Error('timeout')), ms);
  promise.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
});

/** Run an async loader: { data, error, loading, slow, reload }. A failure stays in this section only.
 *  `slow` turns true once loading passes `timeout` ms; loading carries on, and error is set only on rejection. */
export const useLoad = (fn, { timeout = 10000 } = {}) => {
  // Each result remembers its loader: when fn changes (another week, id) the old data reads as loading, not as the new answer.
  const [raw, setS] = useState({ fn, data: null, error: false, loading: true, slow: false });
  const s = raw.fn === fn ? raw : { data: null, error: false, loading: true, slow: false };
  const [n, setN] = useState(0);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => live && setS((p) => (p.fn !== fn ? { fn, data: null, error: false, loading: true, slow: true } : p.loading ? { ...p, slow: true } : p)), timeout);
    fn().then((data) => live && setS({ fn, data, error: false, loading: false, slow: false }))
      .catch(() => live && setS((p) => ({ fn, data: p.fn === fn ? p.data : null, error: true, loading: false, slow: false }))) // a failed re-read keeps the last good data
      .finally(() => clearTimeout(t));
    return () => { live = false; clearTimeout(t); };
  }, [fn, n, timeout]);
  const reload = useCallback(() => { setS((p) => ({ ...p, loading: true, error: false, slow: false })); setN((x) => x + 1); }, []);
  return { data: s.data, error: s.error, loading: s.loading, slow: s.slow, reload };
};
