import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  FileText,
  Layers,
  Loader2,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AdvisorPromptsResponseSchema,
  AdvisorRegenerateResponseSchema,
  AdvisorSendMessageResponseSchema,
  AdvisorThreadDetailResponseSchema,
  AdvisorThreadsResponseSchema,
  LlmRestartResponseSchema,
  LlmSettingsResponseSchema,
  type AdvisorContextPreset,
  type AdvisorThread,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { Button } from '../../components/ui/Button';
import { AdvisorMarkdown } from './AdvisorMarkdown';
import { AdvisorActionsRail } from './AdvisorActionsRail';

const CONTEXT_PRESETS: { value: AdvisorContextPreset; label: string }[] = [
  { value: 'all', label: 'All Finances' },
  { value: 'portfolio', label: 'Portfolio' },
  { value: 'tax', label: 'Taxes' },
  { value: 'cashflow', label: 'Cashflow' },
  { value: 'retirement', label: 'Retirement' },
  { value: 'documents', label: 'Vault Docs' },
];

const SCOPE_LABELS: Record<ViewScope, string> = {
  household: 'Household',
  mine: 'Mine',
  partner: 'Partner',
};

const ROUTE_MAP: Record<string, NavRoute> = {
  overview: 'overview',
  accounts: 'accounts',
  portfolio: 'portfolio',
  transactions: 'transactions',
  cashflow: 'cashflow',
  tax: 'tax',
  forecast: 'forecast',
  calendar: 'calendar',
  strategies: 'strategies',
  credit: 'credit',
  checklist: 'checklist',
  documents: 'documents',
  advisor: 'advisor',
  household: 'household',
  settings: 'settings',
};

function resolveNavRoute(raw: string | null | undefined): NavRoute {
  const cleaned = (raw ?? '').replace(/^\/+/, '').split('?')[0]?.toLowerCase() ?? '';
  return ROUTE_MAP[cleaned] ?? 'overview';
}

function formatRelativeTime(iso: string): string {
  const diffMs = Date.now() - new Date(iso).getTime();
  if (!Number.isFinite(diffMs) || diffMs < 60_000) return 'just now';
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function threadDateBucket(iso: string): 'Today' | 'Yesterday' | 'Earlier' {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Earlier';
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfYesterday = startOfToday - 86_400_000;
  const ts = d.getTime();
  if (ts >= startOfToday) return 'Today';
  if (ts >= startOfYesterday) return 'Yesterday';
  return 'Earlier';
}

export function AdvisorChatPanel({
  scope,
  onNavigate,
}: {
  scope: ViewScope;
  onNavigate: (r: NavRoute) => void;
}) {
  const queryClient = useQueryClient();
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [contextPreset, setContextPreset] = useState<AdvisorContextPreset>('all');
  const [threadSearch, setThreadSearch] = useState('');
  const [draft, setDraft] = useState('');
  const [chatError, setChatError] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [showRail, setShowRail] = useState(true);
  const [mobileTab, setMobileTab] = useState<'chat' | 'history' | 'tasks'>('chat');
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({});
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [addedActionIds, setAddedActionIds] = useState<Record<string, boolean>>({});
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const promptsQuery = useQuery({
    queryKey: ['advisor', 'prompts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/advisor/prompts?scope=${scope}`, {
        schema: AdvisorPromptsResponseSchema,
      }),
  });

  const threadsQuery = useQuery({
    queryKey: ['advisor', 'threads'],
    queryFn: () =>
      apiRequest('/api/v1/advisor/threads', {
        schema: AdvisorThreadsResponseSchema,
      }),
  });

  const llmQuery = useQuery({
    queryKey: ['system', 'llm'],
    queryFn: () =>
      apiRequest('/api/v1/system/llm', {
        schema: LlmSettingsResponseSchema,
      }),
  });

  const threadDetailQuery = useQuery({
    queryKey: ['advisor', 'thread', activeThreadId],
    enabled: activeThreadId !== null,
    queryFn: () =>
      apiRequest(`/api/v1/advisor/threads/${encodeURIComponent(activeThreadId!)}`, {
        schema: AdvisorThreadDetailResponseSchema,
      }),
  });

  const createThread = useMutation({
    mutationFn: (payload: { title?: string; scope?: ViewScope; context_preset?: string }) =>
      apiRequest('/api/v1/advisor/threads', {
        method: 'POST',
        body: payload,
      }) as Promise<{ thread: AdvisorThread }>,
    onSuccess: (res) => {
      setActiveThreadId(res.thread.id);
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
    },
  });

  const renameThread = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      apiRequest(`/api/v1/advisor/threads/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: { title },
      }),
    onSuccess: (_res, vars) => {
      setRenamingId(null);
      setRenameText('');
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'thread', vars.id] });
    },
  });

  const deleteThread = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/advisor/threads/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      }),
    onSuccess: (_res, deletedId) => {
      if (activeThreadId === deletedId) {
        setActiveThreadId(null);
      }
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
    },
  });

  const addChecklistTask = useMutation({
    mutationFn: ({
      title,
      category,
    }: {
      actionId: string;
      title: string;
      category?: string | null | undefined;
    }) =>
      apiRequest('/api/v1/checklist/custom', {
        method: 'POST',
        body: {
          title,
          category: category || 'advisor',
          task_type: 'verify',
        },
      }),
    onSuccess: (_res, vars) => {
      setAddedActionIds((prev) => ({ ...prev, [vars.actionId]: true }));
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
  });

  const sendMessage = useMutation({
    mutationFn: async ({
      content,
      presetOverride,
    }: {
      content: string;
      presetOverride?: AdvisorContextPreset;
    }) => {
      let targetThreadId = activeThreadId;
      const presetToUse = presetOverride ?? contextPreset;
      if (!targetThreadId) {
        const created = (await apiRequest('/api/v1/advisor/threads', {
          method: 'POST',
          body: {
            title: content.slice(0, 60),
            scope,
            context_preset: presetToUse,
          },
        })) as { thread: AdvisorThread };
        targetThreadId = created.thread.id;
        setActiveThreadId(targetThreadId);
      }
      return apiRequest(
        `/api/v1/advisor/threads/${encodeURIComponent(targetThreadId)}/messages`,
        {
          method: 'POST',
          body: {
            content,
            scope,
            context_preset: presetToUse,
          },
          schema: AdvisorSendMessageResponseSchema,
        },
      );
    },
    onSuccess: (res) => {
      setChatError(null);
      setDraft('');
      setActiveThreadId(res.thread.id);
      queryClient.setQueryData(['advisor', 'thread', res.thread.id], (prev: unknown) => {
        const current = prev as { thread: AdvisorThread; messages: unknown[] } | undefined;
        const existingMsgs = current?.messages ?? [];
        return {
          thread: res.thread,
          messages: [...existingMsgs, res.user_message, res.assistant_message],
        };
      });
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'thread', res.thread.id] });
    },
    onError: (err) => {
      setChatError(err instanceof ApiError ? err.message : 'Unable to reach local advisor.');
    },
  });

  const regenerateMessage = useMutation({
    mutationFn: (threadId: string) =>
      apiRequest(`/api/v1/advisor/threads/${encodeURIComponent(threadId)}/regenerate`, {
        method: 'POST',
        schema: AdvisorRegenerateResponseSchema,
      }),
    onSuccess: (res) => {
      setChatError(null);
      queryClient.setQueryData(['advisor', 'thread', res.thread.id], (prev: unknown) => {
        const current = prev as { thread: AdvisorThread; messages: Array<{ role: string }> } | undefined;
        const existingMsgs = current?.messages ?? [];
        const base =
          existingMsgs.length > 0 && existingMsgs[existingMsgs.length - 1]?.role === 'assistant'
            ? existingMsgs.slice(0, -1)
            : existingMsgs;
        return {
          thread: res.thread,
          messages: [...base, res.assistant_message],
        };
      });
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
    },
    onError: (err) => {
      setChatError(err instanceof ApiError ? err.message : 'Unable to regenerate response.');
    },
  });

  const restartAndRetry = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/restart', {
        method: 'POST',
        schema: LlmRestartResponseSchema,
      }),
    onSuccess: () => {
      setChatError(null);
      if (activeThreadId && lastAssistantId) {
        regenerateMessage.mutate(activeThreadId);
      } else if (draft.trim()) {
        sendMessage.mutate({ content: draft.trim() });
      }
    },
    onError: (err) => {
      setChatError(err instanceof ApiError ? err.message : 'Unable to restart Local AI.');
    },
  });

  const messages = threadDetailQuery.data?.messages ?? [];
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages.length, sendMessage.isPending, regenerateMessage.isPending]);

  const handleSend = () => {
    const trimmed = draft.trim();
    if (!trimmed || sendMessage.isPending) return;
    setChatError(null);
    sendMessage.mutate({ content: trimmed });
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const threads = threadsQuery.data?.threads ?? [];
  const filteredThreads = useMemo(() => {
    const q = threadSearch.trim().toLowerCase();
    if (!q) return threads;
    return threads.filter(
      (t) =>
        t.title.toLowerCase().includes(q) ||
        (t.last_message_preview ?? '').toLowerCase().includes(q),
    );
  }, [threads, threadSearch]);

  const groupedThreads = useMemo(() => {
    const groups: Record<'Today' | 'Yesterday' | 'Earlier', AdvisorThread[]> = {
      Today: [],
      Yesterday: [],
      Earlier: [],
    };
    for (const t of filteredThreads) {
      groups[threadDateBucket(t.updated_at)].push(t);
    }
    return groups;
  }, [filteredThreads]);

  const prompts = promptsQuery.data?.prompts ?? [];
  const llm = llmQuery.data;
  const llmDisabled = llm?.provider === 'disabled';
  const lastAssistantMsg = [...messages].reverse().find((m) => m.role === 'assistant') ?? null;
  const lastAssistantId = lastAssistantMsg?.id ?? null;
  const isBusy =
    sendMessage.isPending || regenerateMessage.isPending || restartAndRetry.isPending;
  const showAdvisorFallbackCta =
    Boolean(chatError) || (lastAssistantMsg !== null && !lastAssistantMsg.model_used);

  return (
    <div
      data-testid="advisor-chat-panel"
      className="grid grid-cols-1 lg:grid-cols-12 gap-4 min-h-[600px]"
    >
      {/* Mobile-only Tab Switcher */}
      <div
        data-testid="advisor-mobile-tabs"
        className="lg:hidden grid grid-cols-3 gap-1 rounded-xl border p-1"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        {(
          [
            { id: 'chat', label: 'Chat' },
            { id: 'history', label: 'History' },
            { id: 'tasks', label: 'Tasks' },
          ] as const
        ).map((tab) => {
          const active = mobileTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setMobileTab(tab.id)}
              className="min-h-[40px] rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer"
              style={{
                backgroundColor: active ? 'var(--bg-surface)' : 'transparent',
                color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                boxShadow: active ? 'var(--shadow-card)' : undefined,
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Left Sidebar: Conversation History & Context Controls */}
      <aside
        className={`${mobileTab === 'history' ? 'flex' : 'hidden lg:flex'} lg:col-span-3 rounded-[14px] border p-3.5 flex-col gap-3`}
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <Button
          type="button"
          variant="primary"
          size="sm"
          data-testid="advisor-new-chat-btn"
          onClick={() => {
            setActiveThreadId(null);
            setChatError(null);
            setMobileTab('chat');
            createThread.mutate({ scope, context_preset: contextPreset });
          }}
          className="w-full justify-center"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>New Chat</span>
        </Button>

        {/* Thread Search */}
        <div className="relative flex items-center">
          <Search className="h-3.5 w-3.5 absolute left-2.5 pointer-events-none" style={{ color: 'var(--text-muted)' }} />
          <input
            type="text"
            aria-label="Search conversations"
            data-testid="advisor-thread-search"
            placeholder="Search history…"
            value={threadSearch}
            onChange={(e) => setThreadSearch(e.target.value)}
            className="w-full rounded-lg border pl-8 pr-2.5 py-1.5 text-xs"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-primary)',
            }}
          />
        </div>

        {/* Scope & Context Preset */}
        <div
          className="space-y-2 rounded-xl border p-2.5"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div className="flex items-center justify-between text-[11px]">
            <span style={{ color: 'var(--text-muted)' }}>Active Scope</span>
            <span
              data-testid="advisor-scope-badge"
              className="rounded-full px-2 py-0.5 font-semibold"
              style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
            >
              {SCOPE_LABELS[scope]}
            </span>
          </div>
          <label className="block space-y-1">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              Context Focus
            </span>
            <select
              aria-label="Context Focus"
              data-testid="advisor-context-select"
              value={contextPreset}
              onChange={(e) => setContextPreset(e.target.value as AdvisorContextPreset)}
              className="w-full rounded-lg border px-2.5 py-1.5 text-xs"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--text-primary)',
              }}
            >
              {CONTEXT_PRESETS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* Grouped Thread History List */}
        <div className="flex-1 space-y-2.5 overflow-y-auto max-h-[380px]">
          {filteredThreads.length === 0 ? (
            <div className="px-2 py-4 text-xs text-center" style={{ color: 'var(--text-muted)' }}>
              {threadSearch.trim()
                ? 'No matching conversations.'
                : 'No conversations yet. Pick a starter question or ask anything below.'}
            </div>
          ) : (
            (['Today', 'Yesterday', 'Earlier'] as const).map((bucket) => {
              const items = groupedThreads[bucket];
              if (items.length === 0) return null;
              return (
                <div key={bucket} className="space-y-1.5">
                  <div
                    className="text-[10px] font-semibold uppercase tracking-wider px-1"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    {bucket}
                  </div>
                  {items.map((t) => {
                    const isActive = t.id === activeThreadId;
                    const isRenaming = renamingId === t.id;
                    return (
                      <div
                        key={t.id}
                        data-testid={`advisor-thread-${t.id}`}
                        className="rounded-xl border p-2.5 transition-colors"
                        style={{
                          borderColor: isActive ? 'var(--brand-primary)' : 'var(--border-subtle)',
                          backgroundColor: isActive ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                        }}
                      >
                        {isRenaming ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              if (renameText.trim()) {
                                renameThread.mutate({ id: t.id, title: renameText.trim() });
                              }
                            }}
                            className="flex items-center gap-1"
                          >
                            <input
                              type="text"
                              autoFocus
                              aria-label={`Rename thread ${t.title}`}
                              value={renameText}
                              onChange={(e) => setRenameText(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Escape') {
                                  setRenamingId(null);
                                  setRenameText('');
                                }
                              }}
                              className="flex-1 min-w-0 rounded border px-2 py-1 text-xs"
                              style={{
                                borderColor: 'var(--border-strong)',
                                backgroundColor: 'var(--bg-surface)',
                              }}
                            />
                            <button
                              type="submit"
                              aria-label="Save thread title"
                              className="p-1 rounded cursor-pointer"
                              style={{ color: 'var(--fin-gain)' }}
                            >
                              <Check className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              aria-label="Cancel rename"
                              onClick={() => {
                                setRenamingId(null);
                                setRenameText('');
                              }}
                              className="p-1 rounded cursor-pointer"
                              style={{ color: 'var(--text-muted)' }}
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                          </form>
                        ) : (
                          <div className="flex items-start justify-between gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setActiveThreadId(t.id);
                                setChatError(null);
                                setMobileTab('chat');
                              }}
                              className="flex-1 min-w-0 text-left cursor-pointer"
                            >
                              <div className="flex items-center gap-1.5">
                                <MessageSquare className="h-3 w-3 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                                <span className="text-xs font-semibold truncate">{t.title}</span>
                              </div>
                              <div className="mt-1 flex items-center gap-2 text-[10px]" style={{ color: 'var(--text-muted)' }}>
                                <span>{formatRelativeTime(t.updated_at)}</span>
                                <span
                                  className="rounded-full px-1.5 py-0.2 font-medium"
                                  style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                                >
                                  {t.message_count} msgs
                                </span>
                              </div>
                            </button>
                            <div className="flex items-center gap-0.5 shrink-0">
                              <button
                                type="button"
                                data-testid={`rename-thread-${t.id}`}
                                aria-label={`Rename ${t.title}`}
                                onClick={() => {
                                  setRenamingId(t.id);
                                  setRenameText(t.title);
                                }}
                                className="p-1 rounded hover:bg-black/5 cursor-pointer"
                                style={{ color: 'var(--text-muted)' }}
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                data-testid={`delete-thread-${t.id}`}
                                aria-label={`Delete ${t.title}`}
                                onClick={() => deleteThread.mutate(t.id)}
                                className="p-1 rounded hover:bg-black/5 cursor-pointer"
                                style={{ color: 'var(--status-error)' }}
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              );
            })
          )}
        </div>

        {/* Local AI Status Pill */}
        <div
          data-testid="advisor-llm-badge"
          className="rounded-xl border px-3 py-2 text-[11px] flex items-center justify-between gap-2"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div className="flex items-center gap-1.5 min-w-0">
            <Cpu className="h-3.5 w-3.5 shrink-0" style={{ color: llmDisabled ? 'var(--text-muted)' : 'var(--fin-gain)' }} />
            <span className="truncate font-medium">
              {llmDisabled
                ? 'Local AI Disabled'
                : `${llm?.model || 'gemma4:e4b'} · Local Ollama`}
            </span>
          </div>
          {llmDisabled && (
            <button
              type="button"
              onClick={() => onNavigate('settings')}
              className="font-semibold underline cursor-pointer shrink-0"
              style={{ color: 'var(--brand-primary)' }}
            >
              Settings
            </button>
          )}
        </div>
      </aside>

      {/* Center Agentic Conversation Canvas */}
      <section
        className={`${mobileTab === 'chat' ? 'flex' : 'hidden lg:flex'} ${showRail ? 'lg:col-span-6' : 'lg:col-span-9'} rounded-[14px] border flex-col overflow-hidden`}
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        {/* Canvas Top Bar */}
        <div
          className="flex items-center justify-between gap-2 px-4 py-2.5 border-b text-xs"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div className="flex items-center gap-2 min-w-0">
            <Sparkles className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
            <span className="font-semibold truncate">
              {threadDetailQuery.data?.thread.title ?? 'New Conversation'}
            </span>
          </div>
          <button
            type="button"
            data-testid="advisor-rail-toggle"
            onClick={() => setShowRail((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-secondary)',
            }}
          >
            {showRail ? <PanelRightClose className="h-3.5 w-3.5" /> : <PanelRightOpen className="h-3.5 w-3.5" />}
            <span>Tasks &amp; Insights</span>
          </button>
        </div>

        <div className="flex-1 p-5 overflow-y-auto space-y-4 max-h-[540px]">
          {(!activeThreadId || (messages.length === 0 && !threadDetailQuery.isLoading)) && (
            <div className="space-y-4">
              <div className="space-y-1">
                <div className="inline-flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--brand-primary)' }}>
                  <Sparkles className="h-4 w-4" />
                  <span>Private Local Financial Advisor</span>
                </div>
                <h3 className="text-base font-semibold">
                  Ask anything about your {SCOPE_LABELS[scope].toLowerCase()} finances
                </h3>
                <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  Grounded in your encrypted SQLCipher ledger, portfolio holdings, tax profile, and vault documents — zero cloud LLM calls.
                </p>
              </div>

              {prompts.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5" data-testid="advisor-starter-prompts">
                  {prompts.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      data-testid={`starter-prompt-${p.id}`}
                      disabled={isBusy}
                      onClick={() => {
                        const preset = p.context_preset as AdvisorContextPreset;
                        setContextPreset(preset);
                        sendMessage.mutate({ content: p.prompt, presetOverride: preset });
                      }}
                      className="rounded-xl border p-3 text-left transition-colors hover:border-[var(--brand-primary)] cursor-pointer disabled:opacity-60"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                          {p.title}
                        </span>
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                          style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-muted)' }}
                        >
                          {p.category}
                        </span>
                      </div>
                      <p className="text-[11px] mt-1 line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
                        {p.prompt}
                      </p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {threadDetailQuery.isLoading && activeThreadId && (
            <div className="py-8 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
              Loading conversation…
            </div>
          )}

          {messages.map((m) => {
            const traceOpen = Boolean(expandedTraces[m.id]);
            const isLatestAssistant = m.id === lastAssistantId;
            return (
              <div
                key={m.id}
                data-testid={`advisor-msg-${m.id}`}
                className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                {m.role === 'user' ? (
                  <div
                    className="max-w-[82%] rounded-2xl px-4 py-2.5 text-xs text-white whitespace-pre-wrap"
                    style={{ backgroundColor: 'var(--brand-primary)' }}
                  >
                    {m.content}
                  </div>
                ) : (
                  <div
                    className="w-full max-w-[96%] rounded-2xl border p-4 space-y-3 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    {/* 1. Collapsible Grounded Context Trace */}
                    {m.grounding_steps.length > 0 && (
                      <div
                        className="rounded-xl border overflow-hidden"
                        style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                      >
                        <button
                          type="button"
                          data-testid={`grounding-trace-toggle-${m.id}`}
                          aria-expanded={traceOpen}
                          onClick={() =>
                            setExpandedTraces((prev) => ({ ...prev, [m.id]: !prev[m.id] }))
                          }
                          className="w-full flex items-center justify-between gap-2 px-3 py-1.5 text-[11px] font-medium cursor-pointer"
                          style={{ color: 'var(--text-secondary)' }}
                        >
                          <span className="inline-flex items-center gap-1.5">
                            <Layers className="h-3 w-3" style={{ color: 'var(--brand-primary)' }} />
                            <span>
                              Checked {m.grounding_steps.length} local source
                              {m.grounding_steps.length === 1 ? '' : 's'}
                              {m.model_used ? ` · ${m.model_used}` : ''}
                            </span>
                          </span>
                          {traceOpen ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                        </button>
                        {traceOpen && (
                          <div
                            data-testid={`grounding-trace-body-${m.id}`}
                            className="border-t px-3 py-2 space-y-1 text-[11px]"
                            style={{ borderColor: 'var(--border-subtle)' }}
                          >
                            {m.grounding_steps.map((step, sIdx) => (
                              <div key={sIdx} className="flex items-start gap-2">
                                <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                                  {step.label}:
                                </span>
                                <span style={{ color: 'var(--text-muted)' }}>{step.detail}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* 2. KPI Metric Strip */}
                    {m.key_metrics.length > 0 && (
                      <div
                        data-testid={`advisor-kpi-strip-${m.id}`}
                        className="flex flex-wrap gap-2"
                      >
                        {m.key_metrics.map((km, kIdx) => {
                          const toneColor =
                            km.tone === 'positive'
                              ? 'var(--fin-gain)'
                              : km.tone === 'warning'
                                ? '#B45309'
                                : 'var(--text-primary)';
                          return (
                            <div
                              key={kIdx}
                              className="rounded-xl border px-3 py-1.5"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface)',
                              }}
                            >
                              <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                                {km.label}
                              </div>
                              <div className="text-xs font-bold tabular-nums" style={{ color: toneColor }}>
                                {km.value}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* 3. Rich Markdown Body */}
                    <AdvisorMarkdown content={m.content} />

                    {/* 4. Interactive Suggested Actions */}
                    {m.suggested_actions.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        {m.suggested_actions.map((act) => {
                          if (act.kind === 'create_task') {
                            const added = Boolean(addedActionIds[act.id]);
                            return (
                              <button
                                key={act.id}
                                type="button"
                                data-testid={`suggested-action-${act.id}`}
                                disabled={added || addChecklistTask.isPending}
                                onClick={() =>
                                  addChecklistTask.mutate({
                                    actionId: act.id,
                                    title: act.task_title || act.label,
                                    category: act.task_category,
                                  })
                                }
                                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer disabled:opacity-70"
                                style={{
                                  borderColor: 'var(--brand-primary)',
                                  backgroundColor: 'var(--bg-surface)',
                                  color: added ? 'var(--fin-gain)' : 'var(--brand-primary)',
                                }}
                              >
                                {added ? (
                                  <>
                                    <Check className="h-3 w-3" />
                                    <span>Added ✓</span>
                                  </>
                                ) : (
                                  <>
                                    <Plus className="h-3 w-3" />
                                    <span>Add to Checklist: {act.label}</span>
                                  </>
                                )}
                              </button>
                            );
                          }
                          if (act.kind === 'navigate') {
                            return (
                              <button
                                key={act.id}
                                type="button"
                                data-testid={`suggested-action-${act.id}`}
                                onClick={() => onNavigate(resolveNavRoute(act.route))}
                                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                                style={{
                                  borderColor: 'var(--border-subtle)',
                                  backgroundColor: 'var(--bg-surface)',
                                  color: 'var(--text-primary)',
                                }}
                              >
                                <span>{act.label}</span>
                                <ArrowUpRight className="h-3 w-3" />
                              </button>
                            );
                          }
                          return (
                            <button
                              key={act.id}
                              type="button"
                              data-testid={`suggested-action-${act.id}`}
                              disabled={isBusy}
                              onClick={() =>
                                sendMessage.mutate({ content: act.prompt || act.label })
                              }
                              className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--brand-primary)',
                              }}
                            >
                              <Sparkles className="h-3 w-3" />
                              <span>{act.label}</span>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    {/* 5. Citations + Toolbar (Copy, Regenerate) + Follow-Up Chips */}
                    <div className="pt-1 flex flex-wrap items-center justify-between gap-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {m.context_tags.map((tag) => (
                          <span
                            key={tag}
                            className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                            style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                          >
                            {tag}
                          </span>
                        ))}
                        {m.citations.map((c, idx) => (
                          <button
                            key={`${c.document_id}-${idx}`}
                            type="button"
                            onClick={() => setPreviewDocId(c.document_id)}
                            className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium hover:underline cursor-pointer"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              backgroundColor: 'var(--bg-surface)',
                              color: 'var(--brand-primary)',
                            }}
                          >
                            <FileText className="h-3 w-3" />
                            <span>
                              {c.title} · {c.section_label}
                            </span>
                          </button>
                        ))}
                      </div>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          data-testid={`copy-msg-${m.id}`}
                          onClick={() => {
                            void navigator.clipboard?.writeText(m.content);
                            setCopiedMsgId(m.id);
                            setTimeout(() => setCopiedMsgId(null), 1500);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-medium cursor-pointer"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          {copiedMsgId === m.id ? (
                            <>
                              <Check className="h-3 w-3" />
                              <span>Copied ✓</span>
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" />
                              <span>Copy</span>
                            </>
                          )}
                        </button>
                        {isLatestAssistant && activeThreadId && (
                          <button
                            type="button"
                            data-testid="advisor-regenerate-btn"
                            disabled={isBusy}
                            onClick={() => regenerateMessage.mutate(activeThreadId)}
                            className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-medium cursor-pointer disabled:opacity-50"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              backgroundColor: 'var(--bg-surface)',
                              color: 'var(--text-secondary)',
                            }}
                          >
                            <RefreshCw className={`h-3 w-3 ${regenerateMessage.isPending ? 'animate-spin' : ''}`} />
                            <span>Regenerate</span>
                          </button>
                        )}
                      </div>
                    </div>

                    {m.follow_ups.length > 0 && isLatestAssistant && (
                      <div className="flex flex-wrap gap-1.5 pt-1" data-testid="advisor-followups">
                        {m.follow_ups.map((fu, fIdx) => (
                          <button
                            key={fIdx}
                            type="button"
                            data-testid={`followup-chip-${fIdx}`}
                            disabled={isBusy}
                            onClick={() => sendMessage.mutate({ content: fu })}
                            className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer hover:border-[var(--brand-primary)] disabled:opacity-50"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              backgroundColor: 'var(--bg-surface)',
                              color: 'var(--text-primary)',
                            }}
                          >
                            {fu}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {isBusy && (
            <div
              data-testid="advisor-thinking"
              className="inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              <Loader2 className="h-3.5 w-3.5 animate-spin" style={{ color: 'var(--brand-primary)' }} />
              <span>Inspecting encrypted ledger &amp; portfolio → Synthesizing with Gemma 4…</span>
            </div>
          )}

          {chatError && (
            <div
              role="alert"
              className="rounded-xl px-3 py-2 text-xs font-medium flex items-center justify-between gap-2"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              <span>{chatError}</span>
              <button
                type="button"
                onClick={() => setChatError(null)}
                className="underline cursor-pointer"
              >
                Dismiss
              </button>
            </div>
          )}

          {showAdvisorFallbackCta && (
            <div
              data-testid="advisor-llm-recovery-bar"
              className="rounded-xl border px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--status-stale-bg)',
              }}
            >
              <span className="font-medium" style={{ color: 'var(--text-primary)' }}>
                Local Gemma 4 inference was unavailable — deterministic summary used.
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  data-testid="advisor-restart-retry-btn"
                  disabled={isBusy}
                  onClick={() => restartAndRetry.mutate()}
                  className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold text-white cursor-pointer disabled:opacity-60"
                  style={{ backgroundColor: 'var(--brand-primary)' }}
                >
                  <RefreshCw className={`h-3 w-3 ${restartAndRetry.isPending ? 'animate-spin' : ''}`} />
                  <span>Restart Local AI &amp; Retry</span>
                </button>
                <button
                  type="button"
                  data-testid="advisor-llm-settings-btn"
                  onClick={() => onNavigate('settings')}
                  className="rounded-lg border px-2.5 py-1 font-medium cursor-pointer"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                    color: 'var(--text-primary)',
                  }}
                >
                  Local AI Settings
                </button>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Sticky Bottom Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="border-t p-3 flex items-end gap-2"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
        >
          <textarea
            rows={2}
            data-testid="advisor-chat-input"
            placeholder="Ask your local Gemma 4 advisor… (Enter to send, Shift+Enter for newline)"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            className="flex-1 resize-none rounded-xl border px-3 py-2 text-base sm:text-xs"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-primary)',
            }}
          />
          <Button
            type="submit"
            variant="primary"
            size="sm"
            data-testid="advisor-send-btn"
            className="min-h-[44px] sm:min-h-0"
            disabled={!draft.trim() || isBusy}
          >
            <Send className="h-3.5 w-3.5" />
            <span>Send</span>
          </Button>
        </form>
      </section>

      {/* Right Rail: Tasks, Health Score & Pending Actions */}
      {(showRail || mobileTab === 'tasks') && (
        <div className={`${mobileTab === 'tasks' ? 'block' : 'hidden lg:block'} lg:col-span-3`}>
          <AdvisorActionsRail
            scope={scope}
            onAskPrompt={(prompt) => {
              setMobileTab('chat');
              sendMessage.mutate({ content: prompt });
            }}
          />
        </div>
      )}

      <DocumentPreviewModal
        documentId={previewDocId}
        onClose={() => setPreviewDocId(null)}
      />
    </div>
  );
}
