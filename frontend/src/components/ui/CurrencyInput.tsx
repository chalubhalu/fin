import { useRef, type ClipboardEvent, type FocusEvent, type InputHTMLAttributes } from 'react';
import { getCurrencyExponent } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';

const CURRENCY_SYMBOLS: Record<string, string> = {
  USD: '$',
  CAD: 'C$',
  AUD: 'A$',
  EUR: '€',
  GBP: '£',
  INR: '₹',
  JPY: '¥',
  CHF: 'Fr',
};

export function formatCurrencyInputDisplay(raw: string, currency = 'USD'): string {
  const exp = getCurrencyExponent(currency);
  const cleaned = raw.replace(/[^0-9.-]/g, '');
  if (!cleaned) return '';

  const isNeg = cleaned.startsWith('-');
  const unsigned = cleaned.replace(/-/g, '');
  const dotIdx = unsigned.indexOf('.');

  let intPart = dotIdx >= 0 ? unsigned.slice(0, dotIdx) : unsigned;
  let fracPart = dotIdx >= 0 ? unsigned.slice(dotIdx + 1).replace(/\./g, '') : '';

  // Strip leading zeros except single zero before decimal
  intPart = intPart.replace(/^0+(?=\d)/, '');
  const withCommas = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');

  if (exp === 0 || dotIdx < 0) {
    return `${isNeg ? '-' : ''}${withCommas}`;
  }

  fracPart = fracPart.slice(0, exp);
  return `${isNeg ? '-' : ''}${withCommas || '0'}.${fracPart}`;
}

interface CurrencyInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type'> {
  value: string;
  onValueChange: (formatted: string) => void;
  currency?: string;
  label?: string;
  hint?: string;
  error?: string | null;
  compact?: boolean;
  sensitive?: boolean;
}

export function CurrencyInput({
  value,
  onValueChange,
  currency = 'USD',
  label,
  hint,
  error,
  compact = false,
  sensitive = true,
  className = '',
  id,
  autoComplete,
  onFocus,
  ...rest
}: CurrencyInputProps) {
  const privacyMode = useUiStore((s) => s.privacyMode);
  const masked = sensitive && privacyMode;
  const inputRef = useRef<HTMLInputElement | null>(null);
  const symbol = CURRENCY_SYMBOLS[currency.toUpperCase()] ?? currency;
  const inputId = id ?? (label ? `curr-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}` : undefined);
  const heightCls = compact ? 'h-8 text-xs' : 'h-10 text-sm';

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const rawVal = e.target.value;
    const prevCursor = e.target.selectionStart ?? rawVal.length;
    const digitsBeforeCursor = rawVal.slice(0, prevCursor).replace(/[^0-9.-]/g, '').length;

    const formatted = formatCurrencyInputDisplay(rawVal, currency);
    onValueChange(formatted);

    requestAnimationFrame(() => {
      const el = inputRef.current;
      if (!el) return;
      let count = 0;
      let nextPos = formatted.length;
      for (let i = 0; i < formatted.length; i++) {
        if (count >= digitsBeforeCursor) {
          nextPos = i;
          break;
        }
        if (/[0-9.-]/.test(formatted[i] ?? '')) {
          count += 1;
        }
      }
      el.setSelectionRange(nextPos, nextPos);
    });
  };

  const handleFocus = (e: FocusEvent<HTMLInputElement>) => {
    if (value === '0' || value === '0.00') {
      onValueChange('');
    }
    onFocus?.(e);
  };

  const handlePaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData('text');
    if (pasted) {
      e.preventDefault();
      onValueChange(formatCurrencyInputDisplay(pasted, currency));
    }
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
        <span
          className="absolute left-3 pointer-events-none text-xs font-semibold select-none"
          style={{ color: 'var(--text-muted)' }}
        >
          {symbol}
        </span>
        <input
          ref={inputRef}
          id={inputId}
          type={masked ? 'password' : 'text'}
          inputMode="decimal"
          value={value}
          onChange={handleChange}
          onFocus={handleFocus}
          onPaste={handlePaste}
          onWheel={(e) => e.currentTarget.blur()}
          className={`w-full rounded-[10px] border pl-8 pr-3 tabular-nums transition-colors text-slate-900 dark:text-slate-100 placeholder:text-slate-400 ${heightCls} ${className}`}
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: error ? 'var(--status-error)' : 'var(--border-strong)',
          }}
          {...(masked
            ? { autoComplete: 'off', 'data-privacy-masked': 'true' }
            : autoComplete !== undefined
              ? { autoComplete }
              : {})}
          {...rest}
        />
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
}
