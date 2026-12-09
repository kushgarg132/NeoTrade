import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { shouldClose } from '../../utils/sheetDrag.js';

export default function Sheet({ open, onClose, title, footer, children, wide = false }) {
  const ref = useRef(null);
  const drag = useRef(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    else if (!open && d.open) d.close();
  }, [open]);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    const fire = () => onClose?.();
    d.addEventListener('close', fire);
    d.addEventListener('cancel', fire);
    return () => {
      d.removeEventListener('close', fire);
      d.removeEventListener('cancel', fire);
    };
  }, [onClose]);

  const down = (e) => {
    drag.current = { y: e.clientY, t: e.timeStamp };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e) => {
    if (!drag.current) return;
    const dy = Math.max(0, e.clientY - drag.current.y);
    ref.current.style.transform = `translateY(${dy}px)`;
  };
  const up = (e) => {
    if (!drag.current) return;
    const dy = e.clientY - drag.current.y;
    const ms = e.timeStamp - drag.current.t;
    drag.current = null;
    const d = ref.current;
    d.style.transform = '';
    if (shouldClose({ dy, height: d.offsetHeight, ms })) d.close();
  };
  const dragProps = {
    onPointerDown: down,
    onPointerMove: move,
    onPointerUp: up,
    onPointerCancel: up,
    style: { touchAction: 'none' },
  };

  return (
    <dialog
      ref={ref}
      className={`sheet w-full ${wide ? 'max-w-3xl' : 'max-w-[560px]'} max-h-[92dvh] p-0 overflow-hidden rounded-t-[20px] sm:rounded-[20px] border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]`}
      onClick={(e) => e.target === ref.current && ref.current.close()}
    >
      <div className="flex max-h-[92dvh] flex-col">
        <div {...dragProps} className="sm:cursor-default">
          <div className="mx-auto mt-2 h-1 w-10 rounded-full bg-[var(--border)] sm:hidden" aria-hidden="true" />
          <div className="flex items-center justify-between gap-3 pl-5 pr-1 pt-1">
            <h2 className="text-base font-semibold">{title}</h2>
            <button
              type="button"
              aria-label="Close"
              onClick={() => ref.current.close()}
              onPointerDown={(e) => e.stopPropagation()}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-[var(--text-muted)] hover:text-[var(--text)]"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-3">{children}</div>
        {footer && (
          <div className="sticky bottom-0 border-t border-[var(--border)] bg-[var(--surface)] px-5 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
            {footer}
          </div>
        )}
        {!footer && <div className="pb-[env(safe-area-inset-bottom)]" />}
      </div>
    </dialog>
  );
}
