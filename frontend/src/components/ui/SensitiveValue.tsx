import { useUiStore } from '../../stores/ui-store';
import { formatDecimalQty, formatMinorMoney } from '../../lib/money';

interface SensitiveValueProps {
  kind: 'money' | 'quantity' | 'mask';
  amountMinor?: number;
  currency?: string;
  showCents?: boolean;
  signed?: boolean;
  quantityDecimal?: string;
  maskLast4?: string | null;
  className?: string;
  testId?: string;
}

/**
 * SEC-08 / UX §5.1: DOM-level Privacy Mode redaction.
 * When privacyMode is active, real values are NEVER written to DOM text nodes or aria-labels.
 */
export function SensitiveValue({
  kind,
  amountMinor = 0,
  currency = 'USD',
  showCents = true,
  signed = false,
  quantityDecimal = '0',
  maskLast4,
  className = '',
  testId,
}: SensitiveValueProps) {
  const privacyMode = useUiStore((s) => s.privacyMode);

  if (privacyMode) {
    const maskedText =
      kind === 'money' ? '$•••,•••' : kind === 'quantity' ? '••• sh' : '••••';
    return (
      <span
        data-testid={testId}
        data-privacy="masked"
        aria-label="Hidden amount"
        className={`tabular-nums select-none ${className}`}
      >
        {maskedText}
      </span>
    );
  }

  if (kind === 'money') {
    const display = formatMinorMoney(amountMinor, currency, { showCents, signed });
    const exactTitle = !showCents
      ? formatMinorMoney(amountMinor, currency, { showCents: true, signed })
      : undefined;
    return (
      <span
        data-testid={testId}
        data-privacy="visible"
        title={exactTitle}
        className={`tabular-nums ${className}`}
      >
        {display}
      </span>
    );
  }

  if (kind === 'quantity') {
    return (
      <span data-testid={testId} data-privacy="visible" className={`tabular-nums ${className}`}>
        {formatDecimalQty(quantityDecimal)}
      </span>
    );
  }

  return (
    <span data-testid={testId} data-privacy="visible" className={`tabular-nums ${className}`}>
      {maskLast4 ? `••${maskLast4}` : '—'}
    </span>
  );
}
