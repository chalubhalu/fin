import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, Compass } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { WealthStrategiesResponseSchema, type WealthStrategy } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Select } from '../../components/ui/Select';
import type { NavRoute } from '../../components/layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/tax': 'tax',
  '/taxes': 'tax',
  '/cashflow': 'cashflow',
  '/portfolio': 'portfolio',
  '/forecast': 'forecast',
  '/documents': 'documents',
  '/accounts': 'accounts',
};

export function StrategiesPage({ onNavigate }: { onNavigate: (r: NavRoute) => void }) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [pillarFilter, setPillarFilter] = useState<string>('all');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ['strategies', scope],
    queryFn: () =>
      apiRequest(`/api/v1/strategies?scope=${scope}`, {
        schema: WealthStrategiesResponseSchema,
      }),
  });

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: WealthStrategy['status'] }) =>
      apiRequest(`/api/v1/strategies/${id}`, { method: 'PATCH', body: { status } }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['strategies'] });
    },
  });

  const strategies = (query.data?.strategies ?? []).filter((s) =>
    pillarFilter === 'all' ? true : s.pillar === pillarFilter,
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Compass className="h-5 w-5" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-base font-semibold">Wealth Strategies Explorer</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              100% local deterministic playbooks tailored to your <span className="capitalize">{scope}</span> vault
            </p>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5 text-xs">
        {[
          { id: 'all', label: 'All Playbooks' },
          { id: 'tax', label: 'Tax Optimization' },
          { id: 'retirement', label: 'Retirement' },
          { id: 'cashflow', label: 'Cashflow & Cash' },
          { id: 'portfolio', label: 'Portfolio' },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setPillarFilter(f.id)}
            className="rounded-full px-3 py-1 font-medium cursor-pointer"
            style={
              pillarFilter === f.id
                ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                : { backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }
            }
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4" data-testid="strategies-grid">
        {strategies.map((st) => {
          const isExpanded = expandedId === st.id;
          return (
            <article
              key={st.id}
              data-testid={`strategy-card-${st.id}`}
              className="rounded-[14px] border p-5 min-h-[200px] flex flex-col justify-between space-y-4"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
                opacity: st.status === 'dismissed' ? 0.65 : 1,
              }}
            >
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase"
                      style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                    >
                      {st.pillar}
                    </span>
                    {st.applicable && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
                      >
                        Applies to You
                      </span>
                    )}
                  </div>

                  {st.impact_minor > 0 && (
                    <span className="text-xs font-semibold" style={{ color: 'var(--fin-gain)' }}>
                      Est. Impact: +<SensitiveValue kind="money" amountMinor={st.impact_minor} showCents={false} />
                    </span>
                  )}
                </div>

                <h3 className="text-sm font-semibold">{st.title}</h3>
                <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                  {st.summary}
                </p>

                {isExpanded && st.steps.length > 0 && (
                  <div
                    className="rounded-xl border p-3 space-y-1.5 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <div className="font-semibold text-[11px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                      Playbook Steps
                    </div>
                    {st.steps.map((step, i) => (
                      <div key={i} className="flex items-start gap-2">
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" style={{ color: 'var(--fin-gain)' }} />
                        <span>{step}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div
                className="pt-3 border-t flex flex-wrap items-center justify-between gap-2"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setExpandedId(isExpanded ? null : st.id)}
                    className="text-xs font-semibold cursor-pointer"
                    style={{ color: 'var(--brand-primary)' }}
                  >
                    {isExpanded ? 'Hide Steps' : 'View Playbook'}
                  </button>
                  <button
                    type="button"
                    onClick={() => onNavigate(ROUTE_MAP[st.action_route] ?? 'overview')}
                    className="inline-flex items-center gap-1 text-xs font-medium cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    <span>Open</span>
                    <ArrowRight className="h-3 w-3" />
                  </button>
                </div>

                <div className="w-36">
                  <Select
                    compact
                    aria-label={`Status for ${st.title}`}
                    value={st.status}
                    onChange={(e) =>
                      updateStatus.mutate({
                        id: st.id,
                        status: e.target.value as WealthStrategy['status'],
                      })
                    }
                  >
                    <option value="recommended">Recommended</option>
                    <option value="in_progress">In Progress</option>
                    <option value="completed">Completed</option>
                    <option value="dismissed">Dismissed</option>
                  </Select>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
