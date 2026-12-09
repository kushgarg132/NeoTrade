import { useEffect, useRef, useState } from 'react';

/** Pure core: which flash class a value change earns. */
export const flashFor = (prev, next) => {
  if (typeof prev !== 'number' || typeof next !== 'number' || prev === next) return '';
  return next > prev ? 'flash-gain' : 'flash-loss';
};

/** '' | 'flash-gain' | 'flash-loss' for 300 ms after a numeric value changes (never on first render). */
export const useFlash = (value) => {
  const prev = useRef(value);
  const [cls, setCls] = useState('');
  useEffect(() => {
    const c = flashFor(prev.current, value);
    prev.current = value;
    if (!c) return undefined;
    setCls(c);
    const t = setTimeout(() => setCls(''), 300);
    return () => clearTimeout(t);
  }, [value]);
  return cls;
};

export default useFlash;
