import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Target, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { AnnualGoalsResponseSchema, type ViewScope } from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { formatBpsPercent, parseAmountToMinor } from '../../lib/money';

export function AnnualGoalsTab({ scope }: { scope: ViewScope }) {
  const queryClient = useQueryClient();
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [modalOpen, setModalOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('custom');
  const [targetInput, setTargetInput] = useState('');
  const [contribInput, setContribInput] = useState('');
  const [addByGoal, setAddByGoal] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const goalsQuery = useQuery({
    queryKey: ['goals', 'annual', year, scope],
    queryFn: () =>
      apiRequest(`/api/v1/goals/annual?year=${year}&scope=${scope}`, {
        schema: AnnualGoalsResponseSchema,
      }),
  });

  const createGoal = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/goals/annual', { method: 'POST', body }),
    onSuccess: () => {
      setModalOpen(false);
      setTitle('');
      setTargetInput('');
      setContribInput('');
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['goals'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create goal.'),
  });

  const patchGoal = useMutation({
    mutationFn: ({ id, body }: { id: string; body: unknown }) =>
      apiRequest(`/api/v1/goals/annual/${id}`, { method: 'PATCH', body }),
    onSuccess: (_res, vars) => {
      setAddByGoal((prev) => ({ ...prev, [vars.id]: '' }));
      void queryClient.invalidateQueries({ queryKey: ['goals'] });
    },
  });

  const deleteGoal = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/goals/annual/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['goals'] });
    },
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    const targetMinor = parseAmountToMinor(targetInput || '0', 'USD') ?? 0;
    const contribMinor = parseAmountToMinor(contribInput || '0', 'USD') ?? 0;
    if (!title.trim() || targetMinor <= 0) {
      setError('Enter a goal title and positive target amount.');
      return;
    }
    createGoal.mutate({
      title: title.trim(),
      year,
      category,
      target_minor: targetMinor,
      contributed_minor: contribMinor,
      visibility: 'household',
    });
  };

  const goals = goalsQuery.data?.goals ?? [];

  return (
    <div className="space-y-4" data-testid="annual-goals-tab">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h3 className="text-sm font-semibold">Quantified Annual Goals ({year})</h3>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Statutory 401(k) / Mega Backdoor / HSA / IRA / 529 limits auto-fed from paystubs + custom goals
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Select compact aria-label="Goal year" value={String(year)} onChange={(e) => setYear(Number(e.target.value))}>
            {[new Date().getFullYear() - 1, new Date().getFullYear(), new Date().getFullYear() + 1].map(
              (yr) => (
                <option key={yr} value={String(yr)}>
                  {yr}
                </option>
              ),
            )}
          </Select>
          <Button
            type="button"
            variant="primary"
            size="sm"
            className="whitespace-nowrap shrink-0"
            onClick={() => setModalOpen(true)}
            data-testid="add-annual-goal-btn"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Annual Goal</span>
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {goals.map((g) => {
          const pct = Math.min(100, Math.round(g.progress_bps / 100));
          const complete = g.remaining_minor <= 0;
          const addVal = addByGoal[g.id] ?? '';
          return (
            <section
              key={g.id}
              data-testid={`annual-goal-${g.key}`}
              className="rounded-[14px] border p-4 space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
              }}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h4 className="text-sm font-semibold">{g.title}</h4>
                    {g.is_auto_fed && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
                      >
                        Auto-fed
                      </span>
                    )}
                  </div>
                  <div className="text-xs mt-1 tabular-nums">
                    <SensitiveValue kind="money" amountMinor={g.contributed_minor} showCents={false} />{' '}
                    <span style={{ color: 'var(--text-muted)' }}>
                      / <SensitiveValue kind="money" amountMinor={g.target_minor} showCents={false} /> (
                      {formatBpsPercent(g.progress_bps)})
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                    style={{
                      backgroundColor: complete ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                      color: complete ? 'var(--brand-primary)' : 'var(--text-secondary)',
                    }}
                  >
                    {complete ? 'Completed' : 'In Progress'}
                  </span>
                  {g.is_custom && (
                    <button
                      type="button"
                      aria-label={`Delete ${g.title}`}
                      onClick={() => deleteGoal.mutate(g.id)}
                      className="p-1 cursor-pointer"
                      style={{ color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>

              <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${pct}%`,
                    backgroundColor: complete ? 'var(--fin-gain)' : 'var(--brand-primary)',
                  }}
                />
              </div>

              {g.member_breakdown && g.member_breakdown.length > 0 && (
                <div
                  data-testid={`goal-member-breakdown-${g.key}`}
                  className="rounded-xl border px-3 py-2 space-y-1.5 text-xs"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
                  {g.member_breakdown.map((m, mIdx) => {
                    const memberName = m.display_name ?? m.name ?? `Partner ${mIdx + 1}`;
                    const note = m.eligibility_note ?? m.note;
                    const irsCapMinor =
                      g.key === 'mega_backdoor'
                        ? m.limit_415c_minor
                        : g.key === '401k_pretax'
                          ? m.limit_402g_minor
                          : g.key === 'ira'
                            ? m.limit_ira_minor
                            : null;
                    return (
                      <div
                        key={m.user_id ?? `${g.key}-m-${mIdx}`}
                        className="flex flex-wrap items-center justify-between gap-2"
                      >
                        <div className="flex items-center gap-1.5 flex-wrap min-w-0">
                          <span className="font-medium">{memberName}</span>
                          {m.age != null && (
                            <span
                              className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              Age {m.age}
                            </span>
                          )}
                          {irsCapMinor != null && (
                            <span
                              className="rounded-full px-1.5 py-0.5 text-[10px] font-medium tabular-nums"
                              style={{
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              IRS cap{' '}
                              <SensitiveValue kind="money" amountMinor={irsCapMinor} showCents={false} />
                            </span>
                          )}
                          {note && (
                            <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                              · {note}
                            </span>
                          )}
                        </div>
                        <div className="tabular-nums font-medium shrink-0">
                          <SensitiveValue kind="money" amountMinor={m.contributed_minor} showCents={false} />{' '}
                          <span style={{ color: 'var(--text-muted)' }}>
                            / <SensitiveValue kind="money" amountMinor={m.target_minor} showCents={false} />
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span style={{ color: 'var(--text-secondary)' }}>
                  {complete ? (
                    'Annual target reached!'
                  ) : (
                    <>
                      Pace needed:{' '}
                      <strong>
                        <SensitiveValue kind="money" amountMinor={g.monthly_pace_needed_minor} showCents={false} />
                        /mo
                      </strong>
                    </>
                  )}
                </span>

                {g.is_custom && (
                  <div className="flex items-center gap-1.5">
                    <div className="w-24">
                      <CurrencyInput
                        compact
                        placeholder="Add $"
                        value={addVal}
                        onValueChange={(val) => setAddByGoal((prev) => ({ ...prev, [g.id]: val }))}
                      />
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={!addVal.trim()}
                      onClick={() => {
                        const delta = parseAmountToMinor(addVal, 'USD') ?? 0;
                        if (delta > 0) patchGoal.mutate({ id: g.id, body: { add_contribution_minor: delta } });
                      }}
                    >
                      Log
                    </Button>
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Add Annual Goal">
          <div className="w-full max-w-md rounded-[14px] border p-5 space-y-4" style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)', boxShadow: 'var(--shadow-popover)' }}>
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Add Custom Annual Goal</h3>
              <button type="button" onClick={() => setModalOpen(false)} aria-label="Close modal" className="p-1 cursor-pointer">
                <X className="h-4 w-4" />
              </button>
            </div>
            {error && (
              <div role="alert" className="rounded-lg px-3 py-2 text-xs font-medium" style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}>
                {error}
              </div>
            )}
            <form onSubmit={handleCreate} className="space-y-3">
              <TextInput label="Goal Title" required placeholder="e.g. Emergency Fund Top-Up" value={title} onChange={(e) => setTitle(e.target.value)} />
              <Select label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="emergency_fund">Emergency Fund</option>
                <option value="tax_reserve">Tax Reserve</option>
                <option value="education">529 Education</option>
                <option value="custom">Custom Savings</option>
              </Select>
              <div className="grid grid-cols-2 gap-3">
                <CurrencyInput label="Annual Target" placeholder="0" value={targetInput} onValueChange={setTargetInput} />
                <CurrencyInput label="Already Contributed" placeholder="0" value={contribInput} onValueChange={setContribInput} />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setModalOpen(false)}>Cancel</Button>
                <Button type="submit" variant="primary" size="sm" loading={createGoal.isPending}>Save Goal</Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
