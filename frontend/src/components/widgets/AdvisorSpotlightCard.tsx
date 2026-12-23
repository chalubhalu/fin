import { useState } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Sparkles } from 'lucide-react';
import type { AdvisorRecommendation } from '../../types/api';
import type { NavRoute } from '../layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/portfolio': 'portfolio',
  '/tax': 'tax',
  '/taxes': 'tax',
  '/cashflow': 'cashflow',
  '/forecast': 'forecast',
  '/transactions': 'transactions',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/advisor': 'advisor',
};

export function AdvisorSpotlightCard({
  recommendations,
  hasAccounts = false,
  onNavigate,
}: {
  recommendations: AdvisorRecommendation[];
  hasAccounts?: boolean;
  onNavigate: (r: NavRoute) => void;
}) {
  const [index, setIndex] = useState(0);
  const topRecs = recommendations.slice(0, 3);
  const current = topRecs[index % Math.max(1, topRecs.length)];

  return (
    <section
      data-testid="advisor-spotlight-card"
      className="rounded-[14px] border p-5 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <h3 className="text-sm font-semibold">Advisor Spotlight</h3>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('advisor')}
          className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
          style={{ color: 'var(--brand-primary)' }}
        >
          <span>View all</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </div>

      {!current ? (
        <div className="text-xs py-4" style={{ color: 'var(--text-muted)' }}>
          {hasAccounts
            ? 'No urgent advisor alerts right now. Open Advisor to ask about taxes, portfolio, or cashflow.'
            : 'Add accounts or paystubs to unlock personalized Advisor insights.'}
        </div>
      ) : (
        <>
          <div
            className="rounded-xl border p-3.5 space-y-2"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                style={{
                  backgroundColor:
                    current.severity === 'high'
                      ? 'var(--status-error-bg)'
                      : current.severity === 'medium'
                        ? 'var(--status-stale-bg)'
                        : 'var(--status-fresh-bg)',
                  color:
                    current.severity === 'high'
                      ? 'var(--status-error)'
                      : current.severity === 'medium'
                        ? 'var(--status-stale)'
                        : 'var(--status-fresh)',
                }}
              >
                {current.pillar} · {current.severity}
              </span>
              {current.impact_estimate && (
                <span className="text-[11px] font-semibold" style={{ color: 'var(--fin-gain)' }}>
                  {current.impact_estimate}
                </span>
              )}
            </div>

            <div className="text-sm font-semibold leading-snug">{current.title}</div>
            <p className="text-xs leading-relaxed line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
              {current.rationale}
            </p>

            <button
              type="button"
              onClick={() => onNavigate(ROUTE_MAP[current.action_url] ?? 'advisor')}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold cursor-pointer"
              style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
            >
              <span>{current.action_label}</span>
              <ArrowRight className="h-3 w-3" />
            </button>
          </div>

          {topRecs.length > 1 && (
            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                aria-label="Previous recommendation"
                onClick={() => setIndex((i) => (i - 1 + topRecs.length) % topRecs.length)}
                className="p-1 rounded-md border cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <div className="flex items-center gap-1.5">
                {topRecs.map((r, i) => (
                  <button
                    key={r.id}
                    type="button"
                    aria-label={`Spotlight ${i + 1}`}
                    onClick={() => setIndex(i)}
                    className="h-1.5 rounded-full transition-all cursor-pointer"
                    style={{
                      width: i === index % topRecs.length ? '14px' : '6px',
                      backgroundColor:
                        i === index % topRecs.length ? 'var(--brand-primary)' : 'var(--border-strong)',
                    }}
                  />
                ))}
              </div>
              <button
                type="button"
                aria-label="Next recommendation"
                onClick={() => setIndex((i) => (i + 1) % topRecs.length)}
                className="p-1 rounded-md border cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
