import type { FocusEvent, InputHTMLAttributes } from 'react';

interface NumberInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label?: string;
  suffix?: string;
  error?: string | null;
  compact?: boolean;
  onClearZero?: (next: string) => void;
}

export function NumberInput({
  label,
  suffix,
  error,
  compact = false,
  className = '',
  id,
  value,
  onFocus,
  onClearZero,
  ...rest
}: NumberInputProps) {
  const inputId = id ?? (label ? `num-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}` : undefined);
  const heightCls = compact ? 'h-8 text-xs' : 'h-10 text-sm';

  const handleFocus = (e: FocusEvent<HTMLInputElement>) => {
    if ((value === '0' || value === 0) && onClearZero) {
      onClearZero('');
    }
    onFocus?.(e);
  };

  return (
    <div className="space-y-1 w-full">
      {label && (
        <label
          htmlFor={inputId}
          className="block text-xs font-medium"
          style={{ color: 'var(--text-secondary)' }}
        >
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        <input
          id={inputId}
          type="number"
          value={value}
          onFocus={handleFocus}
          onWheel={(e) => e.currentTarget.blur()}
          className={`w-full rounded-[10px] border pl-3 tabular-nums transition-colors text-slate-900 dark:text-slate-100 placeholder:text-slate-400 ${
            suffix ? 'pr-10' : 'pr-3'
          } ${heightCls} ${className}`}
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: error ? 'var(--status-error)' : 'var(--border-strong)',
          }}
          {...rest}
        />
        {suffix && (
          <span
            className="absolute right-3 pointer-events-none text-xs font-medium select-none"
            style={{ color: 'var(--text-muted)' }}
          >
            {suffix}
          </span>
        )}
      </div>
      {error && (
        <p className="text-[11px] font-medium" style={{ color: 'var(--status-error)' }}>
          {error}
        </p>
      )}
    </div>
  );
}
