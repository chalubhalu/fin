import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Info } from 'lucide-react';
import type { CashflowAuditResponse } from '../../types/api';
import { SensitiveValue } from '../ui/SensitiveValue';

interface CashflowHealthBannerProps {
  audit: CashflowAuditResponse;
  onAction?: (actionRoute: string) => void;
}

export function CashflowHealthBanner({ audit, onAction }: CashflowHealthBannerProps) {
  const [expanded, setExpanded] = useState(false);

  if (audit.flags.length === 0) {
    return (
      <div
        data-testid="cashflow-health-healthy"
        className="inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--status-fresh-bg)',
          borderColor: 'var(--fin-gain)',
          color: 'var(--fin-gain)',
        }}
      >
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
        <span>All {audit.checks_total} integrity checks passed</span>
      </div>
    );
  }

  return (
    <section
      className="rounded-xl border text-xs overflow-hidden"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      <button
        type="button"
        data-testid="cashflow-health-toggle"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left cursor-pointer"
        style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
      >
        <div className="flex items-center gap-2 font-medium" style={{ color: 'var(--text-primary)' }}>
          <AlertTriangle className="h-4 w-4 shrink-0" style={{ color: 'var(--status-warning, #D97706)' }} />
          <span>
            Data Health: {audit.flags.length} item{audit.flags.length === 1 ? '' : 's'} to review (
            {audit.checks_passed}/{audit.checks_total} checks passed)
          </span>
        </div>
        {expanded ? (
          <ChevronDown className="h-4 w-4 shrink-0" style={{ color: 'var(--text-muted)' }} />
        ) : (
          <ChevronRight className="h-4 w-4 shrink-0" style={{ color: 'var(--text-muted)' }} />
        )}
      </button>

      {expanded && (
        <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
          {audit.flags.map((flag) => {
            const isWarn = flag.severity === 'warning';
            return (
              <div
                key={flag.code}
                className="px-4 py-3 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="space-y-1 min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase"
                      style={{
                        backgroundColor: isWarn
                          ? 'rgba(217, 119, 6, 0.14)'
                          : 'var(--bg-surface-subtle)',
                        color: isWarn ? '#B45309' : 'var(--text-secondary)',
                      }}
                    >
                      {isWarn ? (
                        <AlertTriangle className="h-3 w-3" />
                      ) : (
                        <Info className="h-3 w-3" />
                      )}
                      {flag.severity}
                    </span>
                    <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                      {flag.title}
                    </span>
                    {flag.amount_minor != null && (
                      <span className="font-mono font-semibold tabular-nums">
                        <SensitiveValue kind="money" amountMinor={flag.amount_minor} />
                      </span>
                    )}
                  </div>
                  <p style={{ color: 'var(--text-muted)' }}>{flag.detail}</p>
                </div>

                <button
                  type="button"
                  onClick={() => onAction?.(flag.action_route)}
                  className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer whitespace-nowrap"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                    color: 'var(--text-primary)',
                  }}
                >
                  {flag.action_label}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
