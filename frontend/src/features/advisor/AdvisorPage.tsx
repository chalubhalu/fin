import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  Award,
  BookOpen,
  ChevronDown,
  HeartPulse,
  Info,
  X,
} from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { AdvisorRecommendationsResponseSchema } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { InfoTooltip } from '../../components/ui/InfoTooltip';
import { VaultAskBar } from '../../components/ui/VaultAskBar';
import { AdvisorChatPanel } from './AdvisorChatPanel';
import type { NavRoute } from '../../components/layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/portfolio': 'portfolio',
  '/tax': 'tax',
  '/cashflow': 'cashflow',
  '/forecast': 'forecast',
  '/transactions': 'transactions',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/credit': 'credit',
  '/checklist': 'checklist',
  '/strategies': 'strategies',
};

export function AdvisorPage({ onNavigate }: { onNavigate: (r: NavRoute) => void }) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'chat' | 'insights'>('chat');
  const [pillar, setPillar] = useState<'all' | 'portfolio' | 'tax' | 'cashflow' | 'forecast'>('all');
  const [expandedModules, setExpandedModules] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
    if (typeof document !== 'undefined') {
      document.querySelector('main')?.scrollTo?.({ top: 0, behavior: 'auto' });
    }
  }, [tab]);

  const query = useQuery({
    queryKey: ['advisor', 'recommendations', scope],
    staleTime: 60_000,
    queryFn: () =>
      apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
        schema: AdvisorRecommendationsResponseSchema,
      }),
  });

  const dismissRec = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/advisor/recommendations/${encodeURIComponent(id)}/dismiss`, {
        method: 'POST',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['advisor'] });
    },
  });

  const data = query.data;
  const recs = (data?.recommendations ?? []).filter((r) =>
    pillar === 'all' ? true : r.pillar === pillar,
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SegmentedControl
          ariaLabel="Advisor workspace view"
          value={tab}
          onChange={setTab}
          options={[
            { value: 'chat', label: 'Chat' },
            { value: 'insights', label: 'Insights' },
          ]}
        />
        {tab === 'insights' && data && (
          <div className="flex items-center gap-2 text-xs">
            <span
              className="rounded-full px-2.5 py-0.5 font-medium"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              {data.summary_counts.high} High
            </span>
            <span
              className="rounded-full px-2.5 py-0.5 font-medium"
              style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
            >
              {data.summary_counts.medium} Medium
            </span>
            <span
              className="rounded-full px-2.5 py-0.5 font-medium"
              style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
            >
              {data.summary_counts.low} Low
            </span>
          </div>
        )}
      </div>

      {tab === 'chat' && <AdvisorChatPanel scope={scope} onNavigate={onNavigate} />}

      {tab === 'insights' && (
        <>
          {data?.health_score !== undefined && (
        <section
          data-testid="financial-health-card"
          className="rounded-[14px] border p-5 space-y-4"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div
                className="flex h-12 w-12 items-center justify-center rounded-2xl"
                style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
              >
                <HeartPulse className="h-6 w-6" />
              </div>
              <div>
                <div
                  className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider"
                  style={{ color: 'var(--text-muted)' }}
                >
                  <span>Household Financial Health Score</span>
                  <InfoTooltip
                    label="Health Score rubric"
                    content="Weighted 0–100 composite across Cashflow & Savings, Liquidity Runway, Debt-to-Asset Ratio, Diversification, and Tax Efficiency."
                    align="left"
                    testId="advisor-health-rubric-info"
                  />
                </div>
                <div className="flex items-baseline gap-2.5 mt-0.5">
                  <span className="text-3xl font-bold tabular-nums" data-testid="health-score-value">
                    {data.health_score}
                  </span>
                  <span className="text-sm font-medium" style={{ color: 'var(--text-muted)' }}>
                    / 100
                  </span>
                  {data.health_grade && (
                    <span
                      className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
                      style={{
                        backgroundColor:
                          data.health_score >= 70 ? 'var(--status-fresh-bg)' : 'var(--status-stale-bg)',
                        color: data.health_score >= 70 ? 'var(--status-fresh)' : 'var(--status-stale)',
                      }}
                    >
                      {data.health_grade}
                    </span>
                  )}
                </div>
              </div>
            </div>
          </div>

          {data.health_pillars && data.health_pillars.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 pt-1">
              {data.health_pillars.map((hp) => {
                const pct = hp.max_score > 0 ? Math.round((hp.score / hp.max_score) * 100) : 0;
                const barColor =
                  hp.status === 'strong'
                    ? 'var(--fin-gain)'
                    : hp.status === 'fair'
                      ? 'var(--brand-primary)'
                      : 'var(--status-stale)';
                return (
                  <div
                    key={hp.key}
                    className="rounded-xl border p-3 space-y-1.5"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold">{hp.label}</span>
                      <span className="tabular-nums font-semibold">
                        {hp.score}/{hp.max_score}
                      </span>
                    </div>
                    <div
                      className="h-1.5 w-full rounded-full overflow-hidden"
                      style={{ backgroundColor: 'var(--border-subtle)' }}
                    >
                      <div
                        className="h-full rounded-full"
                        style={{ width: `${pct}%`, backgroundColor: barColor }}
                      />
                    </div>
                    <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                      {hp.metric}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {data?.hnw_positioning && (
        <section
          data-testid="hnw-positioning-card"
          className="rounded-[14px] border p-5 space-y-4"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div
                className="flex h-10 w-10 items-center justify-center rounded-xl"
                style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
              >
                <Award className="h-5 w-5" />
              </div>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-sm font-semibold">HNW Wealth Positioning Ladder</h3>
                  {data.hnw_positioning.hnw_tier && (
                    <span
                      data-testid="hnw-tier-badge"
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                      style={{
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {data.hnw_positioning.hnw_tier}
                    </span>
                  )}
                  {data.hnw_positioning.top_pct_label && (
                    <span
                      data-testid="hnw-top-pct-badge"
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                      style={{
                        backgroundColor: 'var(--fin-gain-bg)',
                        color: 'var(--fin-gain)',
                      }}
                    >
                      {data.hnw_positioning.top_pct_label}
                    </span>
                  )}
                </div>
                <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                  {data.hnw_positioning.age_bracket
                    ? `Fed SCF Age Bracket ${data.hnw_positioning.age_bracket}`
                    : 'Fed SCF Net Worth Percentile Ladder'}
                  {data.hnw_positioning.next_tier_label &&
                    data.hnw_positioning.gap_to_next_tier_minor != null && (
                      <>
                        {' '}
                        · Gap to <strong>{data.hnw_positioning.next_tier_label}</strong>:{' '}
                        <SensitiveValue
                          kind="money"
                          amountMinor={data.hnw_positioning.gap_to_next_tier_minor}
                          showCents={false}
                        />
                      </>
                    )}
                </p>
              </div>
            </div>
          </div>

          {data.hnw_positioning.ladder.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-xs">
              {data.hnw_positioning.ladder.map((rung, idx) => {
                const nw = data.hnw_positioning?.net_worth_minor ?? 0;
                const isReached = rung.reached ?? nw >= rung.threshold_minor;
                return (
                  <div
                    key={rung.key ?? `${rung.label}-${idx}`}
                    data-testid={`hnw-rung-${rung.key ?? rung.label}`}
                    className="rounded-xl border p-2.5 space-y-1"
                    style={{
                      borderColor: isReached ? 'var(--brand-primary)' : 'var(--border-subtle)',
                      backgroundColor: isReached ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                    }}
                  >
                    <div
                      className="text-[11px] font-semibold"
                      style={{
                        color: isReached ? 'var(--brand-primary)' : 'var(--text-secondary)',
                      }}
                    >
                      {rung.label}
                    </div>
                    <div className="font-bold tabular-nums">
                      <SensitiveValue
                        kind="money"
                        amountMinor={rung.threshold_minor}
                        showCents={false}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {data?.disclaimer && (
        <div
          className="rounded-xl border px-4 py-2.5 text-xs flex items-center gap-2"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          <Info className="h-4 w-4 shrink-0" />
          <span>{data.disclaimer}</span>
        </div>
      )}

      {/* Ask Your Financial Vault (Local Encrypted RAG) */}
      <VaultAskBar scope={scope} onSelectDocument={() => onNavigate('documents')} />

      {/* Pillar Filter Tabs */}
      <div className="flex flex-wrap gap-1.5 text-xs">
        {(['all', 'portfolio', 'tax', 'cashflow', 'forecast'] as const).map((p) => (
          <button
            key={p}
            type="button"
            onClick={() => setPillar(p)}
            className="rounded-full px-3 py-1 font-medium capitalize cursor-pointer"
            style={
              pillar === p
                ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                : { color: 'var(--text-secondary)' }
            }
          >
            {p === 'all' ? 'All Pillars' : p}
          </button>
        ))}
      </div>

      {/* Recommendations List */}
      <div className="space-y-3">
        {recs.map((rec) => {
          const sevBg =
            rec.severity === 'high'
              ? 'var(--status-error-bg)'
              : rec.severity === 'medium'
                ? 'var(--status-stale-bg)'
                : 'var(--status-fresh-bg)';
          const sevColor =
            rec.severity === 'high'
              ? 'var(--status-error)'
              : rec.severity === 'medium'
                ? 'var(--status-stale)'
                : 'var(--status-fresh)';
          const targetRoute = ROUTE_MAP[rec.action_url] ?? 'overview';

          return (
            <article
              key={rec.id}
              data-testid={`advisor-rec-${rec.id}`}
              className="rounded-[14px] border p-5 space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
              }}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                      style={{ backgroundColor: sevBg, color: sevColor }}
                    >
                      {rec.severity}
                    </span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium uppercase"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {rec.pillar}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold">{rec.title}</h3>
                </div>

                <button
                  type="button"
                  aria-label={`Dismiss ${rec.title}`}
                  onClick={() => dismissRec.mutate(rec.id)}
                  className="p-1 rounded-lg cursor-pointer"
                  style={{ color: 'var(--text-muted)' }}
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                {rec.rationale}
              </p>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <span className="text-xs font-medium" style={{ color: 'var(--fin-gain)' }}>
                  Impact: {rec.impact_estimate}
                </span>
                <button
                  type="button"
                  onClick={() => onNavigate(targetRoute)}
                  className="inline-flex items-center gap-1 text-xs font-semibold cursor-pointer"
                  style={{ color: 'var(--brand-primary)' }}
                >
                  <span>{rec.action_label}</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </article>
          );
        })}

        {recs.length === 0 && (
          <div
            className="rounded-[14px] border p-8 text-center text-xs"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-muted)',
            }}
          >
            No active recommendations in this pillar.
          </div>
        )}
      </div>

      {data?.learning_modules && data.learning_modules.length > 0 && (
        <section
          data-testid="advisor-learning-hub"
          className="rounded-[14px] border p-5 space-y-3"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h3 className="text-sm font-semibold">Interactive HNW Learning Hub</h3>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Curated strategies tailored to your portfolio, tax bracket, and estate profile
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.learning_modules.map((mod) => {
              const isExpanded = Boolean(expandedModules[mod.id]);
              const takeaways = mod.takeaways.length > 0 ? mod.takeaways : mod.key_takeaways;
              const summaryText = mod.summary ?? mod.description ?? '';
              return (
                <div
                  key={mod.id}
                  data-testid={`learning-module-${mod.id}`}
                  className="rounded-xl border p-3.5 space-y-2"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
                  <button
                    type="button"
                    data-testid={`learning-module-toggle-${mod.id}`}
                    onClick={() =>
                      setExpandedModules((prev) => ({ ...prev, [mod.id]: !isExpanded }))
                    }
                    className="w-full flex items-start justify-between gap-2 text-left cursor-pointer"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-xs font-semibold">{mod.title}</span>
                        {mod.category && (
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                            style={{
                              backgroundColor: 'var(--bg-surface)',
                              color: 'var(--text-secondary)',
                            }}
                          >
                            {mod.category}
                          </span>
                        )}
                      </div>
                      {summaryText && (
                        <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                          {summaryText}
                        </p>
                      )}
                    </div>
                    <ChevronDown
                      className={`h-4 w-4 shrink-0 mt-0.5 transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                      style={{ color: 'var(--text-muted)' }}
                    />
                  </button>

                  {mod.relevance_note && (
                    <div className="text-[11px] font-medium" style={{ color: 'var(--brand-primary)' }}>
                      {mod.relevance_note}
                    </div>
                  )}

                  {isExpanded && takeaways.length > 0 && (
                    <ul
                      data-testid={`learning-module-takeaways-${mod.id}`}
                      className="list-disc pl-4 space-y-1 text-xs pt-1 border-t"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {takeaways.map((t, tIdx) => (
                        <li key={tIdx}>{t}</li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}
        </>
      )}
    </div>
  );
}
