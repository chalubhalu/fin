import { ArrowRight, Info } from 'lucide-react';
import type { IncomeReconciliation } from '../../types/api';
import type { NavRoute } from '../layout/AppShell';

export function IncomeReconciliationBanner({
  reconciliation,
  onNavigate,
}: {
  reconciliation?: IncomeReconciliation | null | undefined;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  if (
    !reconciliation ||
    reconciliation.status === 'reconciled' ||
    reconciliation.status === 'no_data' ||
    reconciliation.status === 'filed_return'
  ) {
    return null;
  }

  const targetRoute: NavRoute =
    reconciliation.action_route === '/documents'
      ? 'documents'
      : reconciliation.action_route === '/cashflow'
        ? 'cashflow'
        : 'tax';

  return (
    <div
      data-testid="income-reconciliation-banner"
      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs"
      style={{
        borderColor: 'var(--border-subtle)',
        backgroundColor: 'var(--status-stale-bg)',
        color: 'var(--text-primary)',
      }}
    >
      <div className="flex items-center gap-2 min-w-0">
        <Info className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--status-stale)' }} />
        <span className="leading-snug">{reconciliation.summary}</span>
      </div>
      {reconciliation.action_label && onNavigate && (
        <button
          type="button"
          data-testid="income-reconciliation-cta"
          onClick={() => onNavigate(targetRoute)}
          className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer shrink-0 whitespace-nowrap"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-surface)',
            color: 'var(--text-primary)',
          }}
        >
          <span>{reconciliation.action_label}</span>
          <ArrowRight className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}
