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

  return (
    <div
      role="radiogroup"
      aria-label="Household scope"
      data-testid="scope-switcher"
      className="inline-flex h-[34px] items-center rounded-full p-0.5 border"
      style={{
        backgroundColor: 'var(--bg-surface-subtle)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      {OPTIONS.map((opt) => {
        const active = scope === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            data-testid={`scope-${opt.value}`}
            onClick={() => setScope(opt.value)}
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-all cursor-pointer"
            style={
              active
                ? {
                    backgroundColor: 'var(--bg-surface-elevated)',
                    color: 'var(--text-primary)',
                    boxShadow: 'var(--shadow-card)',
                  }
                : {
                    color: 'var(--text-secondary)',
                  }
            }
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: opt.dotVar }}
            />
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
