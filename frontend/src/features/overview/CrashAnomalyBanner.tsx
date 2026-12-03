import { AlertTriangle, Bell } from 'lucide-react';
import type { NavRoute } from '../../components/layout/AppShell';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { formatBpsPercent } from '../../lib/money';
import type { CrashAnomaly } from '../../types/api';

interface CrashAnomalyBannerProps {
  anomalies: CrashAnomaly[];
  isPending: boolean;
  onResolve: (accountId: string, action: 'restore_prior' | 'accept_reported') => void;
  onNavigate: (r: NavRoute) => void;
}

export function CrashAnomalyBanner({
  anomalies,
  isPending,
  onResolve,
  onNavigate,
}: CrashAnomalyBannerProps) {
  if (anomalies.length === 0) return null;

  return (
    <div
      data-testid="crash-anomaly-banner"
      role="alert"
      className="rounded-[14px] border p-4 space-y-3 text-xs"
      style={{
        backgroundColor: 'var(--status-error-bg)',
        borderColor: 'var(--status-error)',
        color: 'var(--status-error)',
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold">
          <Bell className="h-4 w-4 shrink-0" />
          <span>
            Net Worth Stability Alarm Bell · Circuit Breaker Active ({anomalies.length}{' '}
            {anomalies.length === 1 ? 'account' : 'accounts'})
          </span>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('accounts')}
          className="font-semibold underline cursor-pointer shrink-0"
        >
          Review Accounts
        </button>
      </div>

      <div className="space-y-2">
        {anomalies.map((a) => {
          const priorMinor = a.previous_balance_minor ?? a.protected_balance_minor ?? null;
          const reportedMinor = a.reported_balance_minor ?? a.current_balance_minor ?? null;
          const pctBps = a.drop_pct_bps ?? a.drop_bps ?? null;
          const reasonText = a.reason ?? a.message;
          const isSpike = a.direction === 'liability_spike';
          return (
            <div
              key={a.account_id}
              data-testid={`crash-anomaly-item-${a.account_id}`}
              className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <div className="space-y-1 min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <AlertTriangle
                    className="h-3.5 w-3.5 shrink-0"
                    style={{ color: 'var(--status-error)' }}
                  />
                  <span className="font-semibold text-xs">
                    {a.account_name ?? a.name ?? a.account_id}
                  </span>
                  {a.drop_minor != null && (
                    <span
                      className="rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums"
                      style={{
                        backgroundColor: 'var(--status-error-bg)',
                        color: 'var(--status-error)',
                      }}
                    >
                      {isSpike ? '+' : '−'}
                      <SensitiveValue
                        kind="money"
                        amountMinor={Math.abs(a.drop_minor)}
                        showCents={false}
                      />
                      {pctBps != null ? ` (${formatBpsPercent(pctBps, true)})` : ''}
                    </span>
                  )}
                </div>
                {(priorMinor != null || reportedMinor != null) && (
                  <div
                    className="text-[11px] tabular-nums"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    {priorMinor != null && (
                      <>
                        Prior verified:{' '}
                        <strong style={{ color: 'var(--text-primary)' }}>
                          <SensitiveValue kind="money" amountMinor={priorMinor} showCents={false} />
                        </strong>
                      </>
                    )}
                    {priorMinor != null && reportedMinor != null && ' → '}
                    {reportedMinor != null && (
                      <>
                        Reported:{' '}
                        <strong style={{ color: 'var(--status-error)' }}>
                          <SensitiveValue
                            kind="money"
                            amountMinor={reportedMinor}
                            showCents={false}
                          />
                        </strong>
                      </>
                    )}
                  </div>
                )}
                {reasonText && (
                  <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    {reasonText}
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0 flex-wrap">
                <button
                  type="button"
                  data-testid={`resolve-restore-${a.account_id}`}
                  disabled={isPending}
                  onClick={() => onResolve(a.account_id, 'restore_prior')}
                  className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-white cursor-pointer"
                  style={{ backgroundColor: 'var(--brand-primary)' }}
                >
                  Restore Prior Balance
                </button>
                <button
                  type="button"
                  data-testid={`resolve-accept-${a.account_id}`}
                  disabled={isPending}
                  onClick={() => onResolve(a.account_id, 'accept_reported')}
                  className="rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  Confirm Change Is Real
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
