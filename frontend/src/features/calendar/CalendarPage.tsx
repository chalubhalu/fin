import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarDays, ChevronLeft, ChevronRight, Plus, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { AnnualCalendarResponseSchema, type CalendarEventItem } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { parseAmountToMinor } from '../../lib/money';
import type { NavRoute } from '../../components/layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/tax': 'tax',
  '/taxes': 'tax',
  '/forecast': 'forecast',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/portfolio': 'portfolio',
  '/cashflow': 'cashflow',
};

export function CalendarPage({ onNavigate }: { onNavigate: (r: NavRoute) => void }) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [catFilter, setCatFilter] = useState<string>('all');
  const [modalOpen, setModalOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [eventDate, setEventDate] = useState(() => `${new Date().getFullYear()}-06-15`);
  const [category, setCategory] = useState('compliance');
  const [amountInput, setAmountInput] = useState('');
  const [error, setError] = useState<string | null>(null);

  const currentYear = new Date().getFullYear();
  const currentMonth = new Date().getMonth() + 1;

  const calQuery = useQuery({
    queryKey: ['calendar', 'annual', year, scope],
    queryFn: () =>
      apiRequest(`/api/v1/calendar/annual?year=${year}&scope=${scope}`, {
        schema: AnnualCalendarResponseSchema,
      }),
  });

  const createEvent = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/calendar/events', { method: 'POST', body }),
    onSuccess: () => {
      setModalOpen(false);
      setTitle('');
      setAmountInput('');
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['calendar'] });
      void queryClient.invalidateQueries({ queryKey: ['events'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create event.'),
  });

  const deleteEvent = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/calendar/events/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['calendar'] });
      void queryClient.invalidateQueries({ queryKey: ['events'] });
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const amt = amountInput.trim() ? parseAmountToMinor(amountInput, 'USD') : null;
    createEvent.mutate({
      title: title.trim(),
      event_date: eventDate,
      category,
      amount_minor: amt,
      visibility: 'household',
    });
  };

  const months = calQuery.data?.months ?? [];
  const categoryDotColor = (cat: string) => {
    if (cat === 'tax') return 'var(--brand-primary)';
    if (cat === 'benefits' || cat === 'contributions') return 'var(--fin-gain)';
    if (cat === 'compliance') return 'var(--status-stale)';
    return '#8B5CF6';
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <CalendarDays className="h-5 w-5" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-base font-semibold">12-Month Financial &amp; Tax Calendar</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Federal &amp; State tax deadlines, FBAR, Open Enrollment, Forecast milestones &amp; custom reminders
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-semibold"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
          >
            <button
              type="button"
              aria-label="Previous year"
              onClick={() => setYear((y) => y - 1)}
              className="p-1 cursor-pointer"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <span className="px-2 tabular-nums">{year}</span>
            <button
              type="button"
              aria-label="Next year"
              onClick={() => setYear((y) => y + 1)}
              className="p-1 cursor-pointer"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => setModalOpen(true)}
            data-testid="add-calendar-event-btn"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Custom Event</span>
          </Button>
        </div>
      </div>

      {/* Category Filters */}
      <div className="flex flex-wrap gap-1.5 text-xs">
        {[
          { id: 'all', label: 'All' },
          { id: 'tax', label: 'Tax Deadlines' },
          { id: 'benefits', label: 'Benefits & Contributions' },
          { id: 'compliance', label: 'FBAR & Compliance' },
          { id: 'milestone', label: 'Milestones' },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setCatFilter(f.id)}
            className="rounded-full px-3 py-1 font-medium cursor-pointer"
            style={
              catFilter === f.id
                ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                : { backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }
            }
          >
            {f.label}
          </button>
        ))}
      </div>

      {/* 3x4 Jan-Dec Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4" data-testid="annual-calendar-grid">
        {months.map((m) => {
          const isCurrent = year === currentYear && m.month === currentMonth;
          const filteredEvents = m.events.filter((ev) =>
            catFilter === 'all'
              ? true
              : catFilter === 'benefits'
                ? ev.category === 'benefits' || ev.category === 'contributions'
                : ev.category === catFilter,
          );
          return (
            <section
              key={m.month}
              data-testid={`calendar-month-${m.month}`}
              className="rounded-[14px] border p-4 min-h-[180px] flex flex-col justify-between space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: isCurrent ? 'var(--brand-primary)' : 'var(--border-subtle)',
                borderWidth: isCurrent ? '1.5px' : '1px',
                boxShadow: 'var(--shadow-card)',
              }}
            >
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold">{m.month_name}</span>
                    {isCurrent && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                      >
                        Current
                      </span>
                    )}
                  </div>
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] font-semibold tabular-nums"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-muted)' }}
                  >
                    {filteredEvents.length}
                  </span>
                </div>

                {filteredEvents.length === 0 ? (
                  <div className="text-xs py-4" style={{ color: 'var(--text-muted)' }}>
                    No scheduled items
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {filteredEvents.map((ev: CalendarEventItem) => {
                      const day = ev.event_date.slice(8, 10);
                      return (
                        <div
                          key={ev.id}
                          className="rounded-lg border px-2.5 py-2 flex items-center justify-between gap-2 text-xs"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface-subtle)',
                          }}
                        >
                          <button
                            type="button"
                            onClick={() => {
                              if (ev.action_route) {
                                onNavigate(ROUTE_MAP[ev.action_route] ?? 'calendar');
                              }
                            }}
                            className="flex items-center gap-2 min-w-0 text-left cursor-pointer"
                          >
                            <span
                              className="h-2 w-2 rounded-full shrink-0"
                              style={{ backgroundColor: categoryDotColor(ev.category) }}
                            />
                            <span className="font-mono text-[10px] font-semibold shrink-0" style={{ color: 'var(--text-muted)' }}>
                              {day}
                            </span>
                            <span className="font-medium truncate">{ev.title}</span>
                          </button>

                          <div className="flex items-center gap-1.5 shrink-0">
                            {ev.amount_minor != null && ev.amount_minor > 0 && (
                              <span className="tabular-nums font-semibold">
                                <SensitiveValue kind="money" amountMinor={ev.amount_minor} showCents={false} />
                              </span>
                            )}
                            {ev.source === 'custom' && (
                              <button
                                type="button"
                                aria-label={`Delete ${ev.title}`}
                                onClick={() => deleteEvent.mutate(ev.id)}
                                className="p-0.5 cursor-pointer"
                                style={{ color: 'var(--status-error)' }}
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Add Custom Calendar Event"
        >
          <div
            className="w-full max-w-md rounded-[14px] border p-5 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Add Custom Financial Event</h3>
              <button type="button" onClick={() => setModalOpen(false)} aria-label="Close modal" className="p-1 cursor-pointer">
                <X className="h-4 w-4" />
              </button>
            </div>
            {error && (
              <div role="alert" className="rounded-lg px-3 py-2 text-xs font-medium" style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}>
                {error}
              </div>
            )}
            <form onSubmit={handleSubmit} className="space-y-3">
              <TextInput
                label="Event Title"
                required
                placeholder="e.g. Review Umbrella Policy"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">Date</label>
                  <DatePicker
                    value={eventDate}
                    onChange={setEventDate}
                    ariaLabel="Date"
                    required
                    className="w-full"
                  />
                </div>
                <Select label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="compliance">FBAR &amp; Compliance</option>
                  <option value="tax">Tax Deadline</option>
                  <option value="benefits">Benefits &amp; Contributions</option>
                  <option value="milestone">Milestone</option>
                </Select>
              </div>
              <CurrencyInput
                label="Estimated Amount (optional)"
                placeholder="0"
                value={amountInput}
                onValueChange={setAmountInput}
              />
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setModalOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" loading={createEvent.isPending}>
                  Save Event
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
