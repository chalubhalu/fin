import { useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { FinanceAuditResponseSchema, type FinanceAuditResponse } from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

const AUDIT_PILLARS: { key: string; label: string }[] = [
  { key: 'net_worth', label: 'Net Worth' },
  { key: 'portfolio', label: 'Portfolio' },
  { key: 'cashflow', label: 'Cashflow' },
  { key: 'goals', label: 'Goals' },
];

function getAuditStatusStyle(status: string): { bg: string; color: string; label: string } {
  if (status === 'pass') {
    return { bg: 'var(--status-fresh-bg)', color: 'var(--status-fresh)', label: 'PASS' };
  }
  if (status === 'warn') {
    return { bg: 'var(--status-stale-bg)', color: 'var(--status-stale)', label: 'WARN' };
  }
  return { bg: 'var(--status-error-bg)', color: 'var(--status-error)', label: 'FAIL' };
}

export function FinanceAuditCard({ scope }: { scope: string }) {
  const [runningAudit, setRunningAudit] = useState(false);
  const [auditResult, setAuditResult] = useState<FinanceAuditResponse | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);

  const handleRunAudit = async () => {
    setAuditError(null);
    setRunningAudit(true);
    try {
      const res = await apiRequest(`/api/v1/system/finance-audit?scope=${scope}`, {
        schema: FinanceAuditResponseSchema,
      });
      setAuditResult(res);
    } catch (err) {
      setAuditError(err instanceof ApiError ? err.message : 'Failed to run finance system audit.');
    } finally {
      setRunningAudit(false);
    }
  };

  return (
    <section
      data-testid="finance-audit-card"
      className="rounded-[14px] border p-5 space-y-4"
      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-[15px] font-semibold">First-Principles Finance System Audit</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Verifies {auditResult?.checks.length ?? 26} accounting identities &amp; cross-surface
              invariants across Net Worth, Portfolio, Cashflow, and Goals
            </p>
          </div>
        </div>

        <button
          type="button"
          data-testid="run-finance-audit-btn"
          disabled={runningAudit}
          onClick={() => void handleRunAudit()}
          className="inline-flex items-center gap-1.5 rounded-[10px] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
          style={{ backgroundColor: 'var(--brand-primary)' }}
        >
          <Activity className={`h-3.5 w-3.5 ${runningAudit ? 'animate-pulse' : ''}`} />
          <span>{runningAudit ? 'Running Audit…' : 'Run Finance Audit'}</span>
        </button>
      </div>

      {auditError && (
        <div
          role="alert"
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
        >
          {auditError}
        </div>
      )}

      {auditResult && (
        <div className="space-y-4">
          <div
            data-testid="finance-audit-summary"
            className="rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="flex items-center gap-2 flex-wrap">
              <span
                data-testid="finance-audit-overall-status"
                className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                style={{
                  backgroundColor: getAuditStatusStyle(auditResult.overall_status).bg,
                  color: getAuditStatusStyle(auditResult.overall_status).color,
                }}
              >
                {getAuditStatusStyle(auditResult.overall_status).label}
              </span>
              <span className="font-semibold tabular-nums" data-testid="finance-audit-score">
                {auditResult.score_pct}%
              </span>
              {auditResult.month && (
                <span style={{ color: 'var(--text-muted)' }}>· {auditResult.month}</span>
              )}
            </div>
            <div className="tabular-nums font-medium" style={{ color: 'var(--text-secondary)' }}>
              {auditResult.passed_count} passed / {auditResult.warn_count} warn /{' '}
              {auditResult.fail_count} fail
            </div>
          </div>

          <div className="space-y-3">
            {AUDIT_PILLARS.map((pillar) => {
              const pillarChecks = auditResult.checks.filter((c) => c.pillar === pillar.key);
              if (pillarChecks.length === 0) return null;
              return (
                <div key={pillar.key} className="space-y-1.5">
                  <div
                    className="text-[11px] font-semibold uppercase tracking-wider"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    {pillar.label}
                  </div>
                  <div className="space-y-1.5">
                    {pillarChecks.map((c) => {
                      const st = getAuditStatusStyle(c.status);
                      return (
                        <div
                          key={c.id}
                          data-testid={`finance-audit-check-${c.id}`}
                          className="rounded-xl border p-3 text-xs space-y-1"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface-subtle)',
                          }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 font-semibold min-w-0">
                              {c.status === 'pass' ? (
                                <CheckCircle2
                                  className="h-3.5 w-3.5 shrink-0"
                                  style={{ color: st.color }}
                                />
                              ) : c.status === 'warn' ? (
                                <AlertTriangle
                                  className="h-3.5 w-3.5 shrink-0"
                                  style={{ color: st.color }}
                                />
                              ) : (
                                <XCircle
                                  className="h-3.5 w-3.5 shrink-0"
                                  style={{ color: st.color }}
                                />
                              )}
                              <span className="truncate">{c.title}</span>
                            </div>
                            <span
                              className="rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0"
                              style={{ backgroundColor: st.bg, color: st.color }}
                            >
                              {st.label}
                            </span>
                          </div>
                          {c.detail && (
                            <div style={{ color: 'var(--text-secondary)' }}>{c.detail}</div>
                          )}
                          {(c.expected_minor != null || c.actual_minor != null) && (
                            <div
                              className="tabular-nums text-[11px]"
                              style={{ color: 'var(--text-muted)' }}
                            >
                              {c.expected_minor != null && (
                                <>
                                  Expected:{' '}
                                  <SensitiveValue
                                    kind="money"
                                    amountMinor={c.expected_minor}
                                    showCents={false}
                                  />
                                </>
                              )}
                              {c.expected_minor != null && c.actual_minor != null && ' · '}
                              {c.actual_minor != null && (
                                <>
                                  Actual:{' '}
                                  <SensitiveValue
                                    kind="money"
                                    amountMinor={c.actual_minor}
                                    showCents={false}
                                  />
                                </>
                              )}
                            </div>
                          )}
                          {c.remediation && (
                            <div
                              className="text-[11px] font-medium"
                              style={{ color: 'var(--brand-primary)' }}
                            >
                              Remediation: {c.remediation}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
