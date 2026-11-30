import { Calendar } from 'lucide-react';
import type { UpcomingEvent } from '../../types/api';
import { SensitiveValue } from '../ui/SensitiveValue';
import type { NavRoute } from '../layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/tax': 'tax',
  '/taxes': 'tax',
  '/forecast': 'forecast',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/portfolio': 'portfolio',
  '/cashflow': 'cashflow',
};

export function UpcomingEventsCard({
  events,
  onNavigate,
}: {
  events: UpcomingEvent[];
  onNavigate: (r: NavRoute) => void;
}) {
  return (
    <section
      data-testid="upcoming-events-card"
      className="rounded-[14px] border p-5 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Calendar className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <h3 className="text-sm font-semibold">My Events</h3>
        </div>
        <span
          className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
          style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
        >
          Upcoming
        </span>
      </div>

      {events.length === 0 ? (
        <div className="text-xs py-3" style={{ color: 'var(--text-muted)' }}>
          No upcoming deadlines or alerts.
        </div>
      ) : (
        <div className="space-y-2">
          {events.slice(0, 5).map((ev) => (
            <button
              key={ev.id}
              type="button"
              onClick={() => onNavigate(ROUTE_MAP[ev.action_url] ?? 'overview')}
              className="w-full text-left flex items-center justify-between gap-3 rounded-xl border p-2.5 cursor-pointer hover:opacity-90"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <div
                  className="w-10 h-10 rounded-lg border overflow-hidden flex flex-col items-center justify-center shrink-0"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <div
                    className="w-full text-center text-[8px] font-bold uppercase text-white py-0.5"
                    style={{
                      backgroundColor:
                        ev.severity === 'high' ? 'var(--status-error)' : 'var(--brand-primary)',
                    }}
                  >
                    {ev.month_label}
                  </div>
                  <div className="text-xs font-bold leading-tight">{ev.day_label}</div>
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold truncate">{ev.title}</div>
                  <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                    {ev.days_until === 0 ? 'Today' : `In ${ev.days_until}d`} ·{' '}
                    {ev.kind.replace('_', ' ')}
                  </div>
                </div>
              </div>

              {ev.amount_minor != null && ev.amount_minor > 0 && (
                <div className="text-xs font-semibold tabular-nums shrink-0">
                  <SensitiveValue kind="money" amountMinor={ev.amount_minor} showCents={false} />
                </div>
              )}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
