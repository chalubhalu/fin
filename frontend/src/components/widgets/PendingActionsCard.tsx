import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, ArrowRight, X } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { PendingActionsResponseSchema, type ViewScope } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import type { NavRoute } from '../layout/AppShell';

const EXPECTATION_SECTION_MAP: Record<string, 'income' | 'fixed' | 'everyday' | 'sporadic'> = {
  expect_housing: 'fixed',
  expect_childcare: 'fixed',
  expect_living: 'everyday',
  expect_sporadic: 'sporadic',
  expect_partner_income: 'income',
};

const ROUTE_MAP: Record<string, NavRoute> = {
  '/cashflow': 'cashflow',
  '/tax': 'tax',
  '/taxes': 'tax',
  '/portfolio': 'portfolio',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/forecast': 'forecast',
  '/transactions': 'transactions',
};

export function PendingActionsCard({
  scope,
  filterKind,
  onNavigate,
}: {
  scope: ViewScope;
  filterKind?: 'clarification' | 'expectation';
  onNavigate?: (r: NavRoute) => void;
}) {
  const queryClient = useQueryClient();
  const setCashflowFocusSection = useUiStore((s) => s.setCashflowFocusSection);

  const query = useQuery({
    queryKey: ['pending-actions', scope],
    queryFn: () =>
      apiRequest(`/api/v1/actions/pending?scope=${scope}`, {
        schema: PendingActionsResponseSchema,
      }),
  });

  const dismissAction = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/actions/pending/${encodeURIComponent(id)}/dismiss`, {
        method: 'POST',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['pending-actions'] });
    },
  });

  const actions = (query.data?.actions ?? []).filter((a) =>
    filterKind ? a.kind === filterKind : true,
  );

  if (actions.length === 0) return null;

  return (
    <section
      data-testid="pending-actions-card"
      className="rounded-[14px] border p-4 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4" style={{ color: 'var(--status-stale)' }} />
          <h3 className="text-sm font-semibold">Pending Actions ({actions.length})</h3>
        </div>
      </div>

      <div className="space-y-2">
        {actions.map((act) => (
          <div
            key={act.id}
            data-testid={`pending-action-${act.id}`}
            className="rounded-xl border p-3 space-y-1.5 text-xs"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                  style={{
                    backgroundColor:
                      act.severity === 'high' ? 'var(--status-error-bg)' : 'var(--status-stale-bg)',
                    color: act.severity === 'high' ? 'var(--status-error)' : 'var(--status-stale)',
                  }}
                >
                  {act.kind}
                </span>
                <span className="font-semibold">{act.title}</span>
              </div>
              <button
                type="button"
                aria-label={`Dismiss ${act.title}`}
                onClick={() => dismissAction.mutate(act.id)}
                className="p-0.5 cursor-pointer shrink-0"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <p className="text-[11px] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              {act.description}
            </p>
            {(onNavigate || EXPECTATION_SECTION_MAP[act.id]) && (
              <button
                type="button"
                onClick={() => {
                  const targetSec = EXPECTATION_SECTION_MAP[act.id];
                  if (targetSec) setCashflowFocusSection(targetSec);
                  onNavigate?.(ROUTE_MAP[act.action_route] ?? 'overview');
                }}
                className="inline-flex items-center gap-1 text-[11px] font-semibold cursor-pointer"
                style={{ color: 'var(--brand-primary)' }}
              >
                <span>{act.cta_label}</span>
                <ArrowRight className="h-3 w-3" />
              </button>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
