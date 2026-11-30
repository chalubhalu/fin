import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react';

interface TextInputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: string;
  error?: string | null;
  prefixIcon?: ReactNode;
  suffix?: ReactNode;
  compact?: boolean;
}

export const TextInput = forwardRef<HTMLInputElement, TextInputProps>(function TextInput(
  { label, hint, error, prefixIcon, suffix, compact = false, className = '', id, ...rest },
  ref,
) {
  const inputId = id ?? (label ? `input-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}` : undefined);
  const heightCls = compact ? 'h-8 text-xs' : 'h-10 text-sm';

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
        {prefixIcon && (
          <span
            className="absolute left-3 pointer-events-none flex items-center"
            style={{ color: 'var(--text-muted)' }}
          >
            {prefixIcon}
          </span>
        )}
        <input
          ref={ref}
          id={inputId}
          className={`w-full rounded-[10px] border transition-colors text-slate-900 dark:text-slate-100 placeholder:text-slate-400 ${heightCls} ${
            prefixIcon ? 'pl-9' : 'pl-3'
          } ${suffix ? 'pr-9' : 'pr-3'} ${className}`}
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: error ? 'var(--status-error)' : 'var(--border-strong)',
          }}
          {...rest}
        />
        {suffix && (
          <span
            className="absolute right-3 flex items-center text-xs"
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
      {!error && hint && (
        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
          {hint}
        </p>
      )}
    </div>
  );
});
