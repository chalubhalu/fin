import { useState } from 'react';

export interface FinBrandMarkProps {
  size?: 'sm' | 'md' | 'lg';
  showWordmark?: boolean;
  compact?: boolean;
  className?: string;
  testId?: string;
}

const ICON_SIZE_CLASSES: Record<NonNullable<FinBrandMarkProps['size']>, string> = {
  sm: 'h-7 w-7 rounded-lg',
  md: 'h-8 w-8 rounded-lg',
  lg: 'h-10 w-10 rounded-xl',
};

const TITLE_SIZE_CLASSES: Record<NonNullable<FinBrandMarkProps['size']>, string> = {
  sm: 'text-sm',
  md: 'text-base',
  lg: 'text-lg',
};

function FinMonogramFallback({ className }: { className: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      fill="none"
      className={className}
      role="img"
      aria-label="Fin - Personal Wealth"
    >
      <rect width="64" height="64" rx="16" fill="#0F172A" />
      <rect x="20" y="17" width="8" height="30" rx="3" fill="#FFFFFF" />
      <rect x="20" y="17" width="25" height="7.5" rx="3" fill="#FFFFFF" />
      <rect x="20" y="29.5" width="18" height="7" rx="3" fill="#FFFFFF" />
      <circle cx="42.5" cy="43.5" r="3.5" fill="#10B981" />
    </svg>
  );
}

/**
 * Reusable Fin - Personal Wealth brand lockup rendering the custom icon
 * with an inline geometric SVG fallback and token-styled wordmark.
 */
export function FinBrandMark({
  size = 'md',
  showWordmark = true,
  compact = false,
  className = '',
  testId = 'fin-brand-lockup',
}: FinBrandMarkProps) {
  const [imgFailed, setImgFailed] = useState(false);
  const iconBoxClass = ICON_SIZE_CLASSES[size];
  const titleClass = TITLE_SIZE_CLASSES[size];

  return (
    <span
      data-testid={testId}
      className={`inline-flex items-center ${compact ? 'gap-2' : 'gap-2.5'} shrink-0 ${className}`.trim()}
    >
      <span
        className={`${iconBoxClass} overflow-hidden shrink-0 inline-flex items-center justify-center border`}
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: '#0F172A',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        {imgFailed ? (
          <FinMonogramFallback className="h-full w-full block" />
        ) : (
          <img
            src="/fin-icon.png"
            alt="Fin - Personal Wealth"
            className="h-full w-full object-cover block"
            onError={() => setImgFailed(true)}
          />
        )}
      </span>

      {showWordmark && (
        <span className="flex flex-col items-start text-left leading-none">
          <span
            className={`font-semibold tracking-tight leading-none ${titleClass}`}
            style={{ color: 'var(--text-primary)' }}
          >
            Fin
          </span>
          <span
            className={`${compact ? 'text-[9px]' : 'text-[10px]'} font-medium tracking-wide leading-tight whitespace-nowrap`}
            style={{ color: 'var(--text-muted)' }}
          >
            Personal Wealth
          </span>
        </span>
      )}
    </span>
  );
}
