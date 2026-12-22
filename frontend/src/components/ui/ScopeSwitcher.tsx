import { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { useUiStore } from '../../stores/ui-store';
import type { ViewScope } from '../../types/api';

const OPTIONS: { value: ViewScope; label: string; dotVar: string }[] = [
  { value: 'household', label: 'Household', dotVar: 'var(--scope-household)' },
  { value: 'mine', label: 'Mine', dotVar: 'var(--scope-partner-a)' },
  { value: 'partner', label: 'Partner', dotVar: 'var(--scope-partner-b)' },
];

export function ScopeSwitcher() {
  const scope = useUiStore((s) => s.scope);
  const setScope = useUiStore((s) => s.setScope);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const current = OPTIONS.find((o) => o.value === scope) ?? OPTIONS[0]!;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} data-testid="scope-switcher" className="relative inline-block">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Household scope"
        data-testid={`scope-${current.value}`}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex h-[32px] items-center gap-1.5 rounded-full px-2.5 py-1 border text-xs font-medium cursor-pointer transition-colors"
        style={{
          backgroundColor: 'var(--bg-surface-subtle)',
          borderColor: open ? 'var(--brand-primary)' : 'var(--border-subtle)',
          color: 'var(--text-primary)',
        }}
      >
        <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: current.dotVar }} />
        <span>{current.label}</span>
        <ChevronDown className="h-3 w-3 shrink-0" style={{ color: 'var(--text-muted)' }} />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="Select scope"
          className="absolute left-0 mt-1.5 min-w-[140px] rounded-xl border p-1 shadow-md z-30"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
          }}
        >
          {OPTIONS.map((opt) => {
            const active = scope === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                role="option"
                aria-selected={active}
                data-testid={`scope-${opt.value}`}
                onClick={() => {
                  setScope(opt.value);
                  setOpen(false);
                }}
                className="w-full flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-left cursor-pointer transition-colors"
                style={
                  active
                    ? {
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }
                    : { color: 'var(--text-primary)' }
                }
              >
                <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: opt.dotVar }} />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
