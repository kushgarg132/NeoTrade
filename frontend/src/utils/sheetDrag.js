// Release decision for a drag-to-dismiss sheet: past 30% of its height, or a fast downward flick.
export const shouldClose = ({ dy, height, ms }) =>
  dy > 0.3 * height || (dy > 40 && dy / Math.max(ms, 1) > 0.5);
