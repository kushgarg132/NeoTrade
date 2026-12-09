import React, { useSyncExternalStore } from 'react';
import { subscribe, list, dismiss } from '../../utils/notify';

const Toaster = () => {
  const toasts = useSyncExternalStore(subscribe, list);
  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-4 z-50 flex flex-col items-center gap-2 pointer-events-none bottom-[calc(72px+env(safe-area-inset-bottom))] lg:bottom-6"
    >
      {toasts.map((t) => (
        <button
          key={t.id}
          type="button"
          onClick={() => dismiss(t.id)}
          className="toast-in pointer-events-auto min-h-[44px] max-w-md px-4 py-2 rounded-[12px] border border-[var(--border)] bg-[var(--surface)] text-sm text-left"
          style={{ color: t.tone === 'loss' ? 'var(--loss)' : 'var(--text)' }}
        >
          {t.text}
        </button>
      ))}
    </div>
  );
};

export default Toaster;
