import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, CheckSquare, Clock, Plus } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { ChecklistResponseSchema, type ChecklistItem } from '../../types/api';
import { MemberAvatar } from '../../components/ui/MemberAvatar';
import { Button } from '../../components/ui/Button';
import { DatePicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { formatBpsPercent } from '../../lib/money';
import type { NavRoute } from '../../components/layout/AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  '/overview': 'overview',
  '/': 'overview',
  '/accounts': 'accounts',
  '/portfolio': 'portfolio',
  '/transactions': 'transactions',
  '/cashflow': 'cashflow',
  '/tax': 'tax',
  '/forecast': 'forecast',
  '/calendar': 'calendar',
  '/strategies': 'strategies',
  '/documents': 'documents',
  '/advisor': 'advisor',
  '/credit': 'credit',
  '/household': 'household',
  '/settings': 'settings',
};

const TASK_TYPE_META: Record<string, { label: string; color: string; bg: string }> = {
  verify: {
    label: 'Verify',
    color: 'var(--fin-gain)',
    bg: 'var(--fin-gain-bg)',
  },
  input: {
    label: 'Provide Input',
    color: 'var(--brand-primary)',
    bg: 'var(--brand-subtle)',
  },
  decision: {
    label: 'Make Decision',
    color: 'var(--status-stale)',
    bg: 'var(--status-stale-bg)',
  },
};

function resolveNavRoute(actionRoute?: string | null): NavRoute | null {
  if (!actionRoute) return null;
  if (ROUTE_MAP[actionRoute]) return ROUTE_MAP[actionRoute]!;
  const clean = actionRoute.replace(/^\/+|\/+$/g, '').toLowerCase() as NavRoute;
  return clean || null;
}

export function ChecklistPage({
  currentUserId,
  onNavigate,
}: {
  currentUserId?: string;
  onNavigate: (route: NavRoute) => void;
}) {
  const queryClient = useQueryClient();
  const [selectedMemberId, setSelectedMemberId] = useState<string>('all');
  const [noteByKey, setNoteByKey] = useState<Record<string, string>>({});
  const [customOpen, setCustomOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [taskType, setTaskType] = useState<'verify' | 'input' | 'decision'>('verify');
  const [ownerUserId, setOwnerUserId] = useState<string>(currentUserId ?? '');
  const [dueDate, setDueDate] = useState('');
  const [actionRoute, setActionRoute] = useState('/accounts');
  const [error, setError] = useState<string | null>(null);

  const checklistQuery = useQuery({
    queryKey: ['checklist', selectedMemberId],
    queryFn: () =>
      apiRequest(
        selectedMemberId === 'all'
          ? '/api/v1/checklist'
          : `/api/v1/checklist?member_id=${encodeURIComponent(selectedMemberId)}`,
        { schema: ChecklistResponseSchema },
      ),
  });

  const updateStatusMutation = useMutation({
    mutationFn: ({
      taskKey,
      status,
      noteOrDecision,
    }: {
      taskKey: string;
      status: 'pending' | 'completed' | 'snoozed' | 'dismissed';
      noteOrDecision?: string;
    }) =>
      apiRequest(`/api/v1/checklist/${encodeURIComponent(taskKey)}/status`, {
        method: 'POST',
        body: {
          status,
          decision_value: noteOrDecision || null,
          user_note: noteOrDecision || null,
        },
      }),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to update task.'),
  });

  const createCustomMutation = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/checklist/custom', { method: 'POST', body }),
    onSuccess: () => {
      setCustomOpen(false);
      setTitle('');
      setDescription('');
      setDueDate('');
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create to-do.'),
  });

  const handleCreateCustom = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Task title is required.');
      return;
    }
    createCustomMutation.mutate({
      title: title.trim(),
      description: description.trim(),
      category: 'general',
      task_type: taskType,
      owner_user_id: ownerUserId || null,
      due_date: dueDate || null,
      action_route: actionRoute || null,
    });
  };

  const data = checklistQuery.data;
  const members = data?.members ?? [];
  const items: ChecklistItem[] = (data?.items?.length ? data.items : data?.tasks) ?? [];
  const completedCount = data?.completed_count ?? items.filter((i) => i.status === 'completed').length;
  const totalCount = data?.total_count ?? items.length;
  const completionPct =
    data?.completion_bps != null
      ? Math.min(100, Math.round(data.completion_bps / 100))
      : totalCount > 0
        ? Math.round((completedCount / totalCount) * 100)
        : 100;

  return (
    <div className="space-y-5" data-testid="checklist-page">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <CheckSquare className="h-5 w-5" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-base font-semibold">Per-Profile Financial Action Checklist</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Profile verification, inputs, and strategic decisions tailored to each household member
            </p>
          </div>
        </div>

        <Button
          type="button"
          variant="primary"
          size="sm"
          data-testid="toggle-add-custom-todo"
          onClick={() => setCustomOpen((v) => !v)}
        >
          <Plus className="h-3.5 w-3.5" />
          <span>Add Custom To-Do</span>
        </Button>
      </div>

      {/* Member Profile Selector Tabs + Progress */}
      <section
        className="rounded-[14px] border p-4 space-y-3"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <div className="flex flex-wrap items-center gap-2" data-testid="checklist-member-tabs">
          <button
            type="button"
            data-testid="checklist-member-tab-all"
            onClick={() => setSelectedMemberId('all')}
            className="rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer"
            style={
              selectedMemberId === 'all'
                ? {
                    borderColor: 'var(--brand-primary)',
                    backgroundColor: 'var(--brand-subtle)',
                    color: 'var(--brand-primary)',
                  }
                : { borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }
            }
          >
            All / Shared Household
          </button>
          {members.map((m) => {
            const active = selectedMemberId === m.user_id;
            return (
              <button
                key={m.user_id}
                type="button"
                data-testid={`checklist-member-tab-${m.user_id}`}
                onClick={() => setSelectedMemberId(m.user_id)}
                className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium cursor-pointer"
                style={
                  active
                    ? {
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }
                    : { borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }
                }
              >
                <MemberAvatar
                  displayName={m.display_name}
                  avatarDataUrl={m.avatar_data_url ?? undefined}
                  avatarColor={m.avatar_color ?? undefined}
                  size="xs"
                />
                <span>{m.display_name}</span>
                <span className="tabular-nums text-[11px] opacity-80">
                  {m.completed_count}/{m.total_count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="space-y-1.5 text-xs">
          <div className="flex justify-between">
            <span style={{ color: 'var(--text-secondary)' }}>
              Completed: <strong className="tabular-nums">{completedCount}</strong> /{' '}
              <span className="tabular-nums">{totalCount}</span> tasks
            </span>
            <span className="font-semibold tabular-nums" data-testid="checklist-completion-pct">
              {data?.completion_bps != null
                ? formatBpsPercent(data.completion_bps)
                : `${completionPct}%`}
            </span>
          </div>
          <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
            <div
              className="h-full rounded-full transition-all"
              style={{ width: `${completionPct}%`, backgroundColor: 'var(--brand-primary)' }}
            />
          </div>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
        >
          {error}
        </div>
      )}

      {customOpen && (
        <form
          onSubmit={handleCreateCustom}
          data-testid="custom-todo-form"
          className="rounded-[14px] border p-4 space-y-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <h3 className="text-sm font-semibold">Add Custom To-Do</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <TextInput
              label="Task Title"
              required
              placeholder="e.g. Confirm beneficiary designation on 401(k)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <Select
              label="Task Type"
              value={taskType}
              onChange={(e) => setTaskType(e.target.value as 'verify' | 'input' | 'decision')}
            >
              <option value="verify">Verify</option>
              <option value="input">Provide Input</option>
              <option value="decision">Make Decision</option>
            </Select>
            <TextInput
              label="Description"
              placeholder="Optional instructions or context"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <Select
              label="Assign To"
              value={ownerUserId}
              onChange={(e) => setOwnerUserId(e.target.value)}
            >
              <option value="">Shared Household</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.display_name}
                </option>
              ))}
            </Select>
            <div>
              <label className="block text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                Due Date (optional)
              </label>
              <DatePicker value={dueDate} onChange={setDueDate} allowClear ariaLabel="To-Do Due Date" />
            </div>
            <Select
              label="Target Page"
              value={actionRoute}
              onChange={(e) => setActionRoute(e.target.value)}
            >
              <option value="/accounts">Accounts</option>
              <option value="/documents">Documents Vault</option>
              <option value="/cashflow">Cashflow</option>
              <option value="/forecast">Forecast &amp; Goals</option>
              <option value="/credit">Credit Rating</option>
              <option value="/tax">Taxes</option>
              <option value="/household">Household</option>
              <option value="/overview">Dashboard</option>
            </Select>
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" size="sm" onClick={() => setCustomOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={createCustomMutation.isPending}>
              Create Task
            </Button>
          </div>
        </form>
      )}

      {/* Checklist Task Cards */}
      <div className="space-y-3">
        {items.map((item) => {
          const typeMeta = TASK_TYPE_META[item.task_type] ?? TASK_TYPE_META['verify']!;
          const isCompleted = item.status === 'completed';
          const isSnoozed = item.status === 'snoozed';
          const noteVal =
            noteByKey[item.task_key] ?? item.decision_value ?? item.user_note ?? '';
          const navTarget = resolveNavRoute(item.action_route);
          const ownerLabel = item.owner_name ?? item.owner_display_name;

          return (
            <article
              key={item.task_key}
              data-testid={`checklist-item-${item.task_key}`}
              className="rounded-[14px] border p-4 space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: isCompleted ? 'var(--fin-gain)' : 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
                opacity: isCompleted ? 0.85 : 1,
              }}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                      style={{ backgroundColor: typeMeta.bg, color: typeMeta.color }}
                    >
                      {typeMeta.label}
                    </span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium capitalize"
                      style={{
                        backgroundColor: isCompleted
                          ? 'var(--fin-gain-bg)'
                          : isSnoozed
                            ? 'var(--status-stale-bg)'
                            : 'var(--bg-surface-subtle)',
                        color: isCompleted
                          ? 'var(--fin-gain)'
                          : isSnoozed
                            ? 'var(--status-stale)'
                            : 'var(--text-secondary)',
                      }}
                    >
                      {item.status}
                    </span>
                    {ownerLabel && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        {ownerLabel}
                      </span>
                    )}
                    {item.due_date && (
                      <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        Due {item.due_date}
                      </span>
                    )}
                  </div>
                  <h3 className="text-sm font-semibold">{item.title}</h3>
                  {item.description && (
                    <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                      {item.description}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                  {navTarget && (
                    <button
                      type="button"
                      data-testid={`checklist-open-${item.task_key}`}
                      onClick={() => onNavigate(navTarget)}
                      className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      <span>Open</span>
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid={`checklist-done-${item.task_key}`}
                    disabled={updateStatusMutation.isPending}
                    onClick={() =>
                      updateStatusMutation.mutate({
                        taskKey: item.task_key,
                        status: isCompleted ? 'pending' : 'completed',
                        noteOrDecision: noteVal,
                      })
                    }
                    className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-white cursor-pointer"
                    style={{
                      backgroundColor: isCompleted ? 'var(--text-secondary)' : 'var(--fin-gain)',
                    }}
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    <span>{isCompleted ? 'Reopen' : 'Mark Done'}</span>
                  </button>
                  {!isCompleted && (
                    <button
                      type="button"
                      data-testid={`checklist-snooze-${item.task_key}`}
                      disabled={updateStatusMutation.isPending}
                      onClick={() =>
                        updateStatusMutation.mutate({
                          taskKey: item.task_key,
                          status: 'snoozed',
                          noteOrDecision: noteVal,
                        })
                      }
                      className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <Clock className="h-3 w-3" />
                      <span>Snooze</span>
                    </button>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label={`Note or decision for ${item.title}`}
                  data-testid={`checklist-note-${item.task_key}`}
                  placeholder="Optional decision or note…"
                  value={noteVal}
                  onChange={(e) =>
                    setNoteByKey((prev) => ({ ...prev, [item.task_key]: e.target.value }))
                  }
                  className="flex-1 rounded-lg border px-2.5 py-1 text-xs bg-transparent text-slate-900 dark:text-slate-100 placeholder:text-slate-400"
                  style={{ borderColor: 'var(--border-subtle)' }}
                />
              </div>
            </article>
          );
        })}

        {items.length === 0 && !checklistQuery.isLoading && (
          <div
            className="rounded-[14px] border p-8 text-center text-xs"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-muted)',
            }}
          >
            All checklist tasks are complete for this profile.
          </div>
        )}
      </div>
    </div>
  );
}
