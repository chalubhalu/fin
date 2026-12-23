import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  Circle,
  HeartPulse,
  Plus,
  Sparkles,
  X,
} from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import {
  AdvisorRecommendationsResponseSchema,
  ChecklistResponseSchema,
  PendingActionsResponseSchema,
  type ViewScope,
} from '../../types/api';

export function AdvisorActionsRail({
  scope,
  onAskPrompt,
}: {
  scope: ViewScope;
  onAskPrompt: (prompt: string) => void;
}) {
  const queryClient = useQueryClient();
  const [newTaskTitle, setNewTaskTitle] = useState('');

  const recsQuery = useQuery({
    queryKey: ['advisor', 'recommendations', scope],
    staleTime: 60_000,
    queryFn: () =>
      apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
        schema: AdvisorRecommendationsResponseSchema,
      }),
  });

  const checklistQuery = useQuery({
    queryKey: ['checklist'],
    queryFn: () =>
      apiRequest('/api/v1/checklist', {
        schema: ChecklistResponseSchema,
      }),
  });

  const pendingQuery = useQuery({
    queryKey: ['pending-actions', scope],
    queryFn: () =>
      apiRequest(`/api/v1/actions/pending?scope=${scope}`, {
        schema: PendingActionsResponseSchema,
      }),
  });

  const toggleTask = useMutation({
    mutationFn: ({
      taskKey,
      status,
    }: {
      taskKey: string;
      status: 'pending' | 'completed';
    }) =>
      apiRequest(`/api/v1/checklist/${encodeURIComponent(taskKey)}/status`, {
        method: 'POST',
        body: { status },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
  });

  const createTask = useMutation({
    mutationFn: (title: string) =>
      apiRequest('/api/v1/checklist/custom', {
        method: 'POST',
        body: { title, category: 'advisor', task_type: 'verify' },
      }),
    onSuccess: () => {
      setNewTaskTitle('');
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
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

  const handleAddTask = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = newTaskTitle.trim();
    if (!trimmed || createTask.isPending) return;
    createTask.mutate(trimmed);
  };

  const checklistRaw = checklistQuery.data;
  const tasks = (
    checklistRaw?.items?.length ? checklistRaw.items : checklistRaw?.tasks ?? []
  ).slice(0, 6);
  const pendingActions = (pendingQuery.data?.actions ?? []).slice(0, 4);
  const healthScore = recsQuery.data?.health_score;
  const healthGrade = recsQuery.data?.health_grade;

  return (
    <aside
      data-testid="advisor-actions-rail"
      className="rounded-[14px] border p-4 space-y-4"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      {/* 1. Live Financial Health Score */}
      <div
        className="rounded-xl border p-3 flex items-center justify-between gap-3"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        <div className="flex items-center gap-2.5">
          <div
            className="flex h-9 w-9 items-center justify-center rounded-xl"
            style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
          >
            <HeartPulse className="h-4 w-4" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
              Health Score
            </div>
            <div className="text-sm font-bold tabular-nums">
              {healthScore != null ? `${healthScore}/100` : '—'}
              {healthGrade ? ` (${healthGrade})` : ''}
            </div>
          </div>
        </div>
      </div>

      {/* 2. Interactive Tasks & Checklist */}
      <div className="space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
          Tasks &amp; Checklist
        </div>
        <form onSubmit={handleAddTask} className="flex items-center gap-1.5">
          <input
            type="text"
            placeholder="Quick-add task…"
            aria-label="Quick-add checklist task"
            value={newTaskTitle}
            onChange={(e) => setNewTaskTitle(e.target.value)}
            className="flex-1 min-w-0 rounded-lg border px-2.5 py-1.5 text-xs"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-primary)',
            }}
          />
          <button
            type="submit"
            disabled={!newTaskTitle.trim() || createTask.isPending}
            aria-label="Add checklist task"
            className="rounded-lg p-1.5 text-white cursor-pointer disabled:opacity-50"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </form>

        <div className="space-y-1.5 max-h-[210px] overflow-y-auto">
          {tasks.length === 0 ? (
            <div className="text-xs py-2" style={{ color: 'var(--text-muted)' }}>
              All caught up.
            </div>
          ) : (
            tasks.map((t) => {
              const done = t.status === 'completed';
              return (
                <button
                  key={t.task_key}
                  type="button"
                  data-testid={`rail-task-${t.task_key}`}
                  onClick={() =>
                    toggleTask.mutate({
                      taskKey: t.task_key,
                      status: done ? 'pending' : 'completed',
                    })
                  }
                  className="w-full flex items-start gap-2 rounded-lg border p-2 text-left text-xs cursor-pointer transition-colors"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
                  {done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" style={{ color: 'var(--fin-gain)' }} />
                  ) : (
                    <Circle className="h-3.5 w-3.5 shrink-0 mt-0.5" style={{ color: 'var(--text-muted)' }} />
                  )}
                  <span
                    className={`flex-1 leading-snug ${done ? 'line-through opacity-60' : ''}`}
                    style={{ color: 'var(--text-primary)' }}
                  >
                    {t.title}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* 3. Pending Actions & Ask Gemma */}
      <div className="space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
          Pending Priorities
        </div>
        {pendingActions.length === 0 ? (
          <div className="text-xs py-1" style={{ color: 'var(--text-muted)' }}>
            No pending priorities.
          </div>
        ) : (
          <div className="space-y-2">
            {pendingActions.map((act) => (
              <div
                key={act.id}
                data-testid={`rail-pending-${act.id}`}
                className="rounded-xl border p-2.5 space-y-1.5 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex items-start justify-between gap-1.5">
                  <span className="font-semibold leading-snug" style={{ color: 'var(--text-primary)' }}>
                    {act.title}
                  </span>
                  <button
                    type="button"
                    aria-label={`Dismiss ${act.title}`}
                    onClick={() => dismissAction.mutate(act.id)}
                    className="p-0.5 cursor-pointer shrink-0"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
                <p className="text-[11px] line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
                  {act.description}
                </p>
                <button
                  type="button"
                  data-testid={`ask-gemma-${act.id}`}
                  onClick={() =>
                    onAskPrompt(
                      `Analyze this priority and give me concrete next steps: "${act.title}" — ${act.description}`,
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold cursor-pointer"
                  style={{
                    backgroundColor: 'var(--brand-subtle)',
                    color: 'var(--brand-primary)',
                  }}
                >
                  <Sparkles className="h-3 w-3" />
                  <span>Ask Advisor</span>
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}
