import type { SelectHTMLAttributes } from 'react';
import { ChevronDown } from 'lucide-react';

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  compact?: boolean;
}

export function Select({
  label,
  compact = false,
  className = '',
  id,
  children,
  ...rest
}: SelectProps) {
  const selectId = id ?? (label ? `select-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}` : undefined);
  const heightCls = compact ? 'h-8 text-xs' : 'h-10 text-sm';

  return (
    <div className="space-y-1 w-full">
      {label && (
        <label
          htmlFor={selectId}
          className="block text-xs font-medium"
          style={{ color: 'var(--text-secondary)' }}
        >
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        <select
          id={selectId}
          className={`w-full appearance-none bg-none rounded-[10px] border pl-3 pr-8 transition-colors text-slate-900 dark:text-slate-100 cursor-pointer ${heightCls} ${className}`}
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
            WebkitAppearance: 'none',
          }}
          {...rest}
        >
          {children}
        </select>
        <ChevronDown
          className="h-4 w-4 absolute right-2.5 pointer-events-none"
          style={{ color: 'var(--text-muted)' }}
        />
      </div>
    </div>
  );
}
