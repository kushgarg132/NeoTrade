import React from 'react';

/** Shown when a load passes its ceiling: calm, not an error. */
const StillLoading = ({ onRetry }) => (
  <div role="status" className="flex items-center justify-between gap-3 min-h-11 text-[14px] text-[var(--text-muted)]">
    <span>Still loading.</span>
    {onRetry && (
      <button type="button" onClick={onRetry} className="min-h-11 px-3 font-semibold text-[var(--accent)]">Retry</button>
    )}
  </div>
);

export default StillLoading;
