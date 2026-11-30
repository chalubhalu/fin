/**
 * Exact integer-minor-unit & canonical decimal string formatting.
 * Zero IEEE-754 floating-point aggregation on currency amounts.
 */

const ZERO_DECIMAL_CURRENCIES = new Set(['JPY', 'KRW', 'VND']);

export function getCurrencyExponent(currency = 'USD'): number {
  return ZERO_DECIMAL_CURRENCIES.has(currency.toUpperCase()) ? 0 : 2;
}

export function parseAmountToMinor(raw: string, currency = 'USD'): number | null {
  const cleaned = raw.trim().replace(/[$,\s]/g, '');
  if (!cleaned) return null;
  if (!/^-?\d+(\.\d+)?$/.test(cleaned)) return null;

  const exp = getCurrencyExponent(currency);
  const isNeg = cleaned.startsWith('-');
  const unsigned = isNeg ? cleaned.slice(1) : cleaned;
  const [intPart = '0', fracPart = ''] = unsigned.split('.');

  if (exp === 0) {
    const val = Number(intPart);
    return isNeg ? -val : val;
  }

  const paddedFrac = (fracPart + '00').slice(0, 2);
  const minor = Number(intPart) * 100 + Number(paddedFrac);
  return isNeg ? -minor : minor;
}

export function formatMinorToInputString(amountMinor: number, currency = 'USD'): string {
  const exp = getCurrencyExponent(currency);
  if (exp === 0) return String(Math.trunc(amountMinor));
  const isNeg = amountMinor < 0;
  const absMinor = Math.abs(Math.trunc(amountMinor));
  const major = Math.floor(absMinor / 100);
  const cents = absMinor % 100;
  const prefix = isNeg ? '-' : '';
  return cents === 0 ? `${prefix}${major}` : `${prefix}${major}.${String(cents).padStart(2, '0')}`;
}

export function formatMinorMoney(
  amountMinor: number,
  currency = 'USD',
  options?: { showCents?: boolean; signed?: boolean },
): string {
  if (!Number.isFinite(amountMinor)) return '—';
  const exp = getCurrencyExponent(currency);
  const showCents = exp === 0 ? false : (options?.showCents ?? true);
  const signed = options?.signed ?? false;
  const isNeg = amountMinor < 0;
  const absMinor = Math.abs(Math.trunc(amountMinor));

  const major = exp === 0 ? absMinor : Math.floor(absMinor / 100);
  const cents = exp === 0 ? 0 : absMinor % 100;

  const formattedMajor = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(major);

  const prefix = isNeg ? '−' : signed && amountMinor > 0 ? '+' : '';
  if (!showCents) {
    return `${prefix}${formattedMajor}`;
  }
  const centsStr = String(cents).padStart(2, '0');
  return `${prefix}${formattedMajor}.${centsStr}`;
}

export function formatMinorCompact(amountMinor: number, currency = 'USD'): string {
  if (!Number.isFinite(amountMinor)) return '—';
  const exp = getCurrencyExponent(currency);
  const isNeg = amountMinor < 0;
  const absMajor = exp === 0 ? Math.abs(Math.trunc(amountMinor)) : Math.abs(Math.trunc(amountMinor)) / 100;
  const formatted = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
    notation: absMajor >= 10_000 ? 'compact' : 'standard',
    maximumFractionDigits: absMajor >= 10_000 ? 1 : 0,
  }).format(absMajor);
  return isNeg ? `−${formatted}` : formatted;
}

export function formatBpsPercent(bps: number, signed = false): string {
  if (!Number.isFinite(bps)) return '—';
  const pct = (bps / 100).toFixed(2);
  if (signed && bps > 0) return `+${pct}%`;
  if (bps < 0) return `−${Math.abs(bps / 100).toFixed(2)}%`;
  return `${pct}%`;
}

export function formatDecimalQty(decimalStr: string, maxDecimals = 4): string {
  const trimmed = decimalStr.trim();
  const [intPart = '0', fracPart = ''] = trimmed.split('.');
  const formattedInt = new Intl.NumberFormat('en-US').format(Number(intPart));
  if (!fracPart) return formattedInt;
  const clipped = fracPart.slice(0, maxDecimals).replace(/0+$/, '');
  return clipped ? `${formattedInt}.${clipped}` : formattedInt;
}

export function formatRelativeTime(isoString: string | null): string {
  if (!isoString) return 'Never';
  const ts = Date.parse(isoString);
  if (Number.isNaN(ts)) return 'Unknown';
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return 'Just now';
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}
