import { useLayoutEffect, useRef, useState } from 'react';

/**
 * Geometry of the selected button inside a track, for one sliding pill.
 * Only transform animates (translateX/Y); width and height are set instantly.
 * Re-measures when the track or any button resizes (badges, fonts, wrapping).
 */
export const useSlidePill = (selector, dep) => {
  const ref = useRef(null);
  const [box, setBox] = useState(null);
  useLayoutEffect(() => {
    const track = ref.current;
    if (!track) return undefined;
    const measure = () => {
      const el = track.querySelector(selector);
      setBox((b) => {
        if (!el) return null;
        const n = { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
        return b && b.x === n.x && b.y === n.y && b.w === n.w && b.h === n.h ? b : n;
      });
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(measure);
    ro.observe(track);
    track.querySelectorAll('button').forEach((b) => ro.observe(b));
    return () => ro.disconnect();
  }, [selector, dep]);
  return [ref, box];
};

export const pillStyle = (box) => ({
  width: box?.w ?? 0,
  height: box?.h ?? 0,
  opacity: box ? 1 : 0,
  transform: `translateX(${box?.x ?? 0}px) translateY(${box?.y ?? 0}px)`,
  transition: 'transform var(--dur-2) var(--ease-out)',
});
