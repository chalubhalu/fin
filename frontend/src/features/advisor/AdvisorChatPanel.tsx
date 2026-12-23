import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowUp,
  ArrowUpRight,
  Brain,
  Check,
  Copy,
  History,
  ListTodo,
  MessageSquare,
  Pencil,
  Pin,
  Plus,
  Search,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AdvisorMemoriesResponseSchema,
  AdvisorMemorySchema,
} from '../../types/schemas/advisor';
import {
  AdvisorPromptsResponseSchema,
  AdvisorRegenerateResponseSchema,
  AdvisorThreadDetailResponseSchema,
  AdvisorThreadsResponseSchema,
  LlmRestartResponseSchema,
  LlmSettingsResponseSchema,
  type AdvisorCitation,
  type AdvisorContextPreset,
  type AdvisorMessage,
  type AdvisorThread,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { useUiStore } from '../../stores/ui-store';
import { useAdvisorStreamStore } from '../../stores/advisor-stream-store';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { AdvisorMarkdown } from './AdvisorMarkdown';
import { AdvisorActionsRail } from './AdvisorActionsRail';
import {
  ADVISOR_ROUTE_MAP,
  AdvisorSourceStrip,
  CitationPopover,
} from './AdvisorCitations';
import { streamAdvisorMessage } from './advisorStream';

const CONTEXT_PRESETS: { value: AdvisorContextPreset; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'portfolio', label: 'Portfolio' },
  { value: 'tax', label: 'Taxes' },
  { value: 'cashflow', label: 'Cashflow' },
  { value: 'retirement', label: 'Retirement' },
  { value: 'documents', label: 'Docs' },
];

function resolveNavRoute(raw: string | null | undefined): NavRoute {
  const cleaned = (raw ?? '').trim().toLowerCase();
  if (cleaned in ADVISOR_ROUTE_MAP) return ADVISOR_ROUTE_MAP[cleaned]!;
  const slug = cleaned.replace(/^\/+/, '').split('?')[0] ?? '';
  if (`/${slug}` in ADVISOR_ROUTE_MAP) return ADVISOR_ROUTE_MAP[`/${slug}`]!;
  return 'overview';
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

interface StreamingState {
  phase: 'Searching vault…' | 'Drafting…';
  content: string;
  citations: AdvisorCitation[];
  context_tags: string[];
  model: string | null;
}

export function AdvisorChatPanel({
  scope,
  onNavigate,
}: {
  scope: ViewScope;
  onNavigate: (r: NavRoute) => void;
}) {
  const queryClient = useQueryClient();
  const activeThreadId = useAdvisorStreamStore((s) => s.activeThreadId);
  const setActiveThreadId = useAdvisorStreamStore((s) => s.setActiveThreadId);
  const streaming = useAdvisorStreamStore((s) =>
    s.activeThreadId ? (s.streamingByThread[s.activeThreadId] ?? null) : null,
  );
  const chatError = useAdvisorStreamStore((s) =>
    s.activeThreadId ? (s.errorByThread[s.activeThreadId] ?? null) : null,
  );
  const setChatError = (msg: string | null) => {
    if (!activeThreadId) return;
    if (msg === null) {
      useAdvisorStreamStore.getState().clearError(activeThreadId);
    } else {
      useAdvisorStreamStore.setState((s) => ({
        errorByThread: { ...s.errorByThread, [activeThreadId]: msg },
      }));
    }
  };
  const [contextPreset, setContextPreset] = useState<AdvisorContextPreset>('all');
  const [threadSearch, setThreadSearch] = useState('');
  const [draft, setDraft] = useState('');
  const [editingMsgId, setEditingMsgId] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [memoryDraft, setMemoryDraft] = useState('');
  const [memoryCategory, setMemoryCategory] = useState<'goal' | 'preference' | 'tax_strategy' | 'risk_tolerance' | 'decision'>('preference');
  const [tasksOpen, setTasksOpen] = useState(false);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [addedActionIds, setAddedActionIds] = useState<Record<string, boolean>>({});
  const [openCitation, setOpenCitation] = useState<{ msgId: string; index: number } | null>(null);
  const [expandedSourcesMsgId, setExpandedSourcesMsgId] = useState<string | null>(null);

  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const hasAutoResumedRef = useRef(false);
  const pendingPromptHandledRef = useRef<string | null>(null);
  const pendingAdvisorPrompt = useUiStore((s) => s.pendingAdvisorPrompt);
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);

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
    placeholderData: () => undefined,
    queryFn: () =>
      apiRequest(`/api/v1/advisor/threads/${encodeURIComponent(activeThreadId!)}`, {
        schema: AdvisorThreadDetailResponseSchema,
      }),
  });

  const memoriesQuery = useQuery({
    queryKey: ['advisor', 'memories', scope],
    queryFn: () =>
      apiRequest(`/api/v1/advisor/memories?scope=${scope}`, {
        schema: AdvisorMemoriesResponseSchema,
      }),
    retry: false,
  });

  const addMemoryMutation = useMutation({
    mutationFn: (payload: { content: string; category: string; scope: ViewScope }) =>
      apiRequest('/api/v1/advisor/memories', {
        method: 'POST',
        body: payload,
        schema: AdvisorMemorySchema,
      }),
    onSuccess: () => {
      setMemoryDraft('');
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'memories'] });
    },
  });

  const patchMemoryMutation = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { is_pinned?: boolean; content?: string; category?: string } }) =>
      apiRequest(`/api/v1/advisor/memories/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body,
        schema: AdvisorMemorySchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'memories'] });
    },
  });

  const deleteMemoryMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/advisor/memories/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['advisor', 'memories'] });
    },
  });

  const createThread = useMutation({
    mutationFn: (payload: { title?: string; scope?: ViewScope; context_preset?: string }) =>
      apiRequest('/api/v1/advisor/threads', {
        method: 'POST',
        body: payload,
      }) as Promise<{ thread: AdvisorThread }>,
    onSuccess: (res) => {
      setActiveThreadId(res.thread.id);
      setHistoryOpen(false);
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

  const sendMessage = async ({
    content,
    presetOverride,
    editFromMessageId,
  }: {
    content: string;
    presetOverride?: AdvisorContextPreset;
    editFromMessageId?: string | null;
  }) => {
    const trimmed = content.trim();
    if (!trimmed || streaming) return;

    setDraft('');
    setEditingMsgId(null);
    setOpenCitation(null);

    const presetToUse = presetOverride ?? contextPreset;
    await useAdvisorStreamStore.getState().sendMessage(queryClient, {
      threadId: activeThreadId,
      content: trimmed,
      scope,
      contextPreset: presetToUse,
      editFromMessageId,
    });
  };

  const handleStopStreaming = () => {
    if (activeThreadId) {
      useAdvisorStreamStore.getState().stopStream(queryClient, activeThreadId);
    }
  };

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
        void sendMessage({ content: draft.trim() });
      }
    },
    onError: (err) => {
      setChatError(err instanceof ApiError ? err.message : 'Unable to restart Local AI.');
    },
  });

  const activeThreadData = activeThreadId ? threadDetailQuery.data : undefined;
  const messages = activeThreadData?.messages ?? [];
  useEffect(() => {
    const el = messagesContainerRef.current;
    if (!el) return;
    if (typeof el.scrollTo === 'function') {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages.length, streaming?.content, regenerateMessage.isPending]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(160, Math.max(44, el.scrollHeight))}px`;
  }, [draft]);

  const handleSend = () => {
    const trimmed = draft.trim();
    if (!trimmed || streaming || regenerateMessage.isPending) return;
    void sendMessage({
      content: trimmed,
      editFromMessageId: editingMsgId,
    });
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const threads = threadsQuery.data?.threads ?? [];
  useEffect(() => {
    if (
      !hasAutoResumedRef.current &&
      activeThreadId === null &&
      threads.length > 0
    ) {
      hasAutoResumedRef.current = true;
      setActiveThreadId(threads[0]!.id);
    }
  }, [threads, activeThreadId]);

  useEffect(() => {
    if (!pendingAdvisorPrompt || threadsQuery.isLoading || streaming) return;
    if (pendingPromptHandledRef.current === pendingAdvisorPrompt) return;
    pendingPromptHandledRef.current = pendingAdvisorPrompt;
    const prompt = pendingAdvisorPrompt;
    setPendingAdvisorPrompt(null);
    void sendMessage({ content: prompt }).finally(() => {
      pendingPromptHandledRef.current = null;
    });
  }, [pendingAdvisorPrompt, threadsQuery.isLoading, streaming, setPendingAdvisorPrompt]);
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
    Boolean(streaming) || regenerateMessage.isPending || restartAndRetry.isPending;
  const showAdvisorFallbackCta =
    Boolean(chatError) ||
    (!streaming && lastAssistantMsg !== null && !lastAssistantMsg.model_used);

  return (
    <div
      data-testid="advisor-chat-panel"
      className="pt-1.5 sm:pt-1 h-[calc(100dvh-11rem-env(safe-area-inset-bottom))] md:h-[calc(100dvh-9rem)] flex flex-col max-w-[760px] mx-auto w-full"
    >
      {/* Sleek Minimal Header */}
      <header className="shrink-0 flex items-center justify-between gap-1.5 pt-1 pb-3 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
        <div className="flex items-center gap-1.5 min-w-0">
          <button
            type="button"
            data-testid="advisor-history-toggle"
            onClick={() => {
              setHistoryOpen((prev) => !prev);
              setMemoryOpen(false);
              setTasksOpen(false);
            }}
            className="inline-flex items-center gap-1 rounded-lg border px-2 sm:px-2.5 py-1.5 min-h-[36px] text-xs font-medium cursor-pointer shrink-0"
            style={{
              borderColor: historyOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: historyOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              color: historyOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <History className="h-3.5 w-3.5" />
            <span>History</span>
          </button>
          <span
            className="hidden sm:inline text-xs font-medium truncate px-1.5"
            style={{ color: 'var(--text-secondary)' }}
          >
            {activeThreadData?.thread.title ?? 'New Conversation'}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            data-testid="advisor-memory-toggle"
            onClick={() => {
              setMemoryOpen((prev) => !prev);
              setHistoryOpen(false);
              setTasksOpen(false);
            }}
            className="inline-flex items-center gap-1 rounded-lg border px-2 sm:px-2.5 py-1.5 min-h-[36px] text-xs font-medium cursor-pointer"
            style={{
              borderColor: memoryOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: memoryOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              color: memoryOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <Brain className="h-3.5 w-3.5" />
            <span>Memory</span>
          </button>
          <button
            type="button"
            data-testid="advisor-header-new-btn"
            onClick={() => {
              hasAutoResumedRef.current = true;
              setActiveThreadId(null);
              setChatError(null);
              setEditingMsgId(null);
              setOpenCitation(null);
              setExpandedSourcesMsgId(null);
              setHistoryOpen(false);
              setMemoryOpen(false);
              setTasksOpen(false);
              setDraft('');
              textareaRef.current?.focus();
            }}
            className="inline-flex items-center gap-1 rounded-lg border px-2 sm:px-2.5 py-1.5 min-h-[36px] text-xs font-medium cursor-pointer"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-secondary)',
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New</span>
          </button>
          <button
            type="button"
            data-testid="advisor-rail-toggle"
            onClick={() => {
              setTasksOpen((prev) => !prev);
              setHistoryOpen(false);
              setMemoryOpen(false);
            }}
            className="inline-flex items-center gap-1 rounded-lg border px-2 sm:px-2.5 py-1.5 min-h-[36px] text-xs font-medium cursor-pointer"
            style={{
              borderColor: tasksOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: tasksOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              color: tasksOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <ListTodo className="h-3.5 w-3.5" />
            <span>Tasks</span>
          </button>
        </div>
      </header>

      {/* Collapsible History Slide-Over Drawer (same UX on mobile & desktop) */}
      {historyOpen && (
        <aside
          data-testid="advisor-history-drawer"
          className="mt-2 rounded-2xl border p-3.5 space-y-3 shadow-md"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
          }}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold">Conversations</span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                data-testid="advisor-new-chat-btn"
                onClick={() => {
                  hasAutoResumedRef.current = true;
                  setActiveThreadId(null);
                  setChatError(null);
                  createThread.mutate({ scope, context_preset: contextPreset });
                }}
                className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium cursor-pointer"
                style={{
                  backgroundColor: 'var(--brand-primary)',
                  color: '#fff',
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                <span>New chat</span>
              </button>
              <button
                type="button"
                aria-label="Close history"
                onClick={() => setHistoryOpen(false)}
                className="p-1 rounded cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="relative flex items-center">
            <Search
              className="h-3.5 w-3.5 absolute left-2.5 pointer-events-none"
              style={{ color: 'var(--text-muted)' }}
            />
            <input
              type="text"
              aria-label="Search conversations"
              data-testid="advisor-thread-search"
              placeholder="Search history…"
              value={threadSearch}
              onChange={(e) => setThreadSearch(e.target.value)}
              className="w-full rounded-lg border pl-8 pr-2.5 py-1.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-primary)',
              }}
            />
          </div>

          <div className="space-y-2.5 max-h-[280px] overflow-y-auto pr-0.5">
            {filteredThreads.length === 0 ? (
              <div className="text-xs py-4 text-center" style={{ color: 'var(--text-muted)' }}>
                {threads.length > 0 ? 'No conversations match your search.' : 'No conversations yet.'}
              </div>
            ) : (
              (['Today', 'Yesterday', 'Earlier'] as const).map((bucket) => {
                const items = groupedThreads[bucket];
                if (items.length === 0) return null;
                return (
                  <div key={bucket} className="space-y-1">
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
                          className="rounded-xl border p-2 transition-colors"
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
                            <div className="flex items-center justify-between gap-2">
                              <button
                                type="button"
                                onClick={() => {
                                  setActiveThreadId(t.id);
                                  setChatError(null);
                                  setHistoryOpen(false);
                                }}
                                className="flex-1 min-w-0 text-left cursor-pointer"
                              >
                                <div className="flex items-center gap-1.5">
                                  <MessageSquare
                                    className="h-3 w-3 shrink-0"
                                    style={{ color: 'var(--brand-primary)' }}
                                  />
                                  <span className="text-xs font-medium truncate">{t.title}</span>
                                </div>
                                <div className="text-[10px] pl-4.5" style={{ color: 'var(--text-muted)' }}>
                                  {t.message_count} msgs · {formatRelativeTime(t.updated_at)}
                                </div>
                              </button>
                              <div className="flex items-center gap-0.5 shrink-0">
                                <button
                                  type="button"
                                  aria-label={`Rename ${t.title}`}
                                  data-testid={`rename-thread-${t.id}`}
                                  onClick={() => {
                                    setRenamingId(t.id);
                                    setRenameText(t.title);
                                  }}
                                  className="p-1 rounded cursor-pointer"
                                  style={{ color: 'var(--text-muted)' }}
                                >
                                  <Pencil className="h-3 w-3" />
                                </button>
                                <button
                                  type="button"
                                  aria-label={`Delete ${t.title}`}
                                  data-testid={`delete-thread-${t.id}`}
                                  onClick={() => deleteThread.mutate(t.id)}
                                  className="p-1 rounded cursor-pointer"
                                  style={{ color: 'var(--text-muted)' }}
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
        </aside>
      )}

      {/* Collapsible Persistent Memory Drawer */}
      {memoryOpen && (
        <div
          data-testid="advisor-memory-drawer"
          className="mt-2 rounded-2xl border p-3.5 shadow-md space-y-3 text-xs"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
          }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold">
              <Brain className="h-3.5 w-3.5" style={{ color: 'var(--brand-primary)' }} />
              <span>Persistent Advisor Memory</span>
            </div>
            <button
              type="button"
              aria-label="Close memory"
              onClick={() => setMemoryOpen(false)}
              className="p-1 rounded cursor-pointer"
              style={{ color: 'var(--text-muted)' }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!memoryDraft.trim() || addMemoryMutation.isPending) return;
              addMemoryMutation.mutate({
                content: memoryDraft.trim(),
                category: memoryCategory,
                scope,
              });
            }}
            className="flex flex-wrap items-center gap-1.5"
          >
            <input
              type="text"
              data-testid="advisor-memory-add-input"
              placeholder="+ Teach Fin… (e.g. Prefer W-4 over quarterlies)"
              value={memoryDraft}
              onChange={(e) => setMemoryDraft(e.target.value)}
              className="flex-1 min-w-[170px] rounded-lg border px-2.5 py-1.5 text-xs"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            />
            <select
              aria-label="Memory category"
              value={memoryCategory}
              onChange={(e) => setMemoryCategory(e.target.value as typeof memoryCategory)}
              className="rounded-lg border px-2 py-1.5 text-xs"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <option value="goal">Goal</option>
              <option value="preference">Preference</option>
              <option value="tax_strategy">Tax Strategy</option>
              <option value="risk_tolerance">Risk Tolerance</option>
              <option value="decision">Decision</option>
            </select>
            <button
              type="submit"
              data-testid="advisor-memory-add-btn"
              disabled={!memoryDraft.trim() || addMemoryMutation.isPending}
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              Save
            </button>
          </form>

          <div className="space-y-1.5 max-h-52 overflow-y-auto">
            {(memoriesQuery.data?.memories ?? []).length === 0 ? (
              <p className="text-[11px] py-2" style={{ color: 'var(--text-muted)' }}>
                No saved memories yet. Teach Fin a preference or goal above.
              </p>
            ) : (
              (memoriesQuery.data?.memories ?? []).map((m) => (
                <div
                  key={m.id}
                  data-testid={`advisor-memory-${m.id}`}
                  className="rounded-xl border px-2.5 py-2 flex items-start justify-between gap-2"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-1">
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[10px] font-medium capitalize"
                        style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                      >
                        {m.category.replace('_', ' ')}
                      </span>
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: m.is_pinned ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                          color: m.is_pinned ? 'var(--brand-primary)' : 'var(--text-muted)',
                        }}
                      >
                        {m.is_pinned ? 'Pinned' : m.source_kind === 'conversation' ? 'Learned' : 'Saved'}
                      </span>
                    </div>
                    <p className="text-[11px] leading-snug" style={{ color: 'var(--text-primary)' }}>
                      {m.content}
                    </p>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      aria-label={m.is_pinned ? 'Unpin memory' : 'Pin memory'}
                      title={m.is_pinned ? 'Unpin memory' : 'Pin memory'}
                      onClick={() =>
                        patchMemoryMutation.mutate({ id: m.id, body: { is_pinned: !m.is_pinned } })
                      }
                      className="p-1 rounded cursor-pointer"
                      style={{ color: m.is_pinned ? 'var(--brand-primary)' : 'var(--text-muted)' }}
                    >
                      <Pin className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label="Forget memory"
                      title="Forget memory"
                      onClick={() => deleteMemoryMutation.mutate(m.id)}
                      className="p-1 rounded cursor-pointer"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
            Stored encrypted locally. Fin uses this across all conversations.
          </div>
        </div>
      )}

      {/* Collapsible Tasks Slide-Over Drawer (closed by default) */}
      {tasksOpen && (
        <div
          data-testid="advisor-tasks-drawer"
          className="mt-2 rounded-2xl border p-3.5 shadow-md"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
          }}
        >
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold">Tasks &amp; Pending Actions</span>
            <button
              type="button"
              aria-label="Close tasks"
              onClick={() => setTasksOpen(false)}
              className="p-1 rounded cursor-pointer"
              style={{ color: 'var(--text-muted)' }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <AdvisorActionsRail
            scope={scope}
            onAskPrompt={(prompt) => {
              setTasksOpen(false);
              void sendMessage({ content: prompt });
            }}
          />
        </div>
      )}

      {/* Open Single-Column Reading Canvas */}
      <div
        ref={messagesContainerRef}
        data-testid="advisor-messages-scroll"
        className="flex-1 min-h-0 overflow-y-auto py-5 pb-2 space-y-6"
      >
        {messages.length === 0 && !streaming ? (
          <div className="py-10 sm:py-16 flex flex-col items-center text-center space-y-5">
            <div className="space-y-1.5">
              <h2 className="text-xl sm:text-2xl font-semibold tracking-tight">
                Ask about your money
              </h2>
              <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                Grounded locally in your ledger &amp; vault
              </p>
            </div>

            {prompts.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 w-full max-w-[600px]">
                {prompts.slice(0, 4).map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    data-testid={`advisor-starter-${p.id}`}
                    onClick={() => {
                      const preset = p.context_preset as AdvisorContextPreset;
                      if (CONTEXT_PRESETS.some((cp) => cp.value === preset)) {
                        setContextPreset(preset);
                      }
                      void sendMessage({ content: p.prompt, presetOverride: preset });
                    }}
                    className="rounded-xl border px-3.5 py-2.5 text-left text-xs font-medium transition-colors cursor-pointer hover:opacity-90"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                      color: 'var(--text-primary)',
                    }}
                  >
                    {p.title}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          messages.map((m) => {
            const isUser = m.role === 'user';
            const isLastAssistant = m.id === lastAssistantId;
            const citations = m.citations ?? [];
            const activeCitation =
              openCitation && openCitation.msgId === m.id
                ? citations.find((c, idx) => (c.index ?? idx + 1) === openCitation.index) ?? null
                : null;

            if (isUser) {
              return (
                <div key={m.id} className="group flex justify-end items-start gap-1.5">
                  <button
                    type="button"
                    aria-label="Edit message"
                    data-testid={`edit-msg-${m.id}`}
                    onClick={() => {
                      setEditingMsgId(m.id);
                      setDraft(m.content);
                      textareaRef.current?.focus();
                    }}
                    className="opacity-70 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity p-1.5 rounded-lg cursor-pointer mt-1"
                    style={{ color: 'var(--text-muted)' }}
                    title="Edit & continue from here"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <div
                    data-testid={`advisor-msg-${m.id}`}
                    className="max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap"
                    style={{
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--text-primary)',
                    }}
                  >
                    {m.content}
                  </div>
                </div>
              );
            }

            return (
              <article
                key={m.id}
                data-testid={`advisor-msg-${m.id}`}
                className="space-y-2.5 min-w-0 max-w-full"
              >
                <AdvisorMarkdown
                  content={m.content}
                  citations={citations}
                  showCitations={expandedSourcesMsgId === m.id}
                  onCiteClick={(idx) =>
                    setOpenCitation((prev) =>
                      prev && prev.msgId === m.id && prev.index === idx
                        ? null
                        : { msgId: m.id, index: idx },
                    )
                  }
                />

                {/* 1 Minimal Hairline Action Row (Copy + Sources only) */}
                <div
                  className="flex flex-wrap items-center gap-2 pt-1 text-[11px]"
                  style={{ color: 'var(--text-muted)' }}
                >
                  <button
                    type="button"
                    data-testid={`copy-msg-${m.id}`}
                    onClick={() => {
                      void navigator.clipboard?.writeText(m.content);
                      setCopiedMsgId(m.id);
                      setTimeout(() => setCopiedMsgId(null), 1500);
                    }}
                    className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 cursor-pointer hover:underline"
                  >
                    {copiedMsgId === m.id ? (
                      <Check className="h-3 w-3" style={{ color: 'var(--fin-gain)' }} />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    <span>{copiedMsgId === m.id ? 'Copied' : 'Copy'}</span>
                  </button>

                  {citations.length > 0 && (
                    <button
                      type="button"
                      data-testid="advisor-sources-toggle"
                      aria-expanded={expandedSourcesMsgId === m.id}
                      onClick={() =>
                        setExpandedSourcesMsgId((prev) => (prev === m.id ? null : m.id))
                      }
                      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 cursor-pointer hover:underline"
                    >
                      <span>
                        Sources ({citations.length}) {expandedSourcesMsgId === m.id ? '▴' : '▾'}
                      </span>
                    </button>
                  )}
                </div>

                {citations.length > 0 && expandedSourcesMsgId === m.id && (
                  <div className="space-y-1">
                    <AdvisorSourceStrip
                      citations={citations}
                      activeIdx={openCitation?.msgId === m.id ? openCitation.index : null}
                      onSelect={(idx) =>
                        setOpenCitation((prev) =>
                          prev && prev.msgId === m.id && prev.index === idx
                            ? null
                            : { msgId: m.id, index: idx },
                        )
                      }
                    />
                    {m.model_used && (
                      <div className="text-[10px] px-1 pt-0.5" style={{ color: 'var(--text-muted)' }}>
                        Model: {m.model_used}
                      </div>
                    )}
                  </div>
                )}

                {activeCitation && (
                  <CitationPopover
                    citation={activeCitation}
                    onClose={() => setOpenCitation(null)}
                    onOpenDocument={(docId) => setPreviewDocId(docId)}
                    onNavigate={onNavigate}
                  />
                )}

                {/* Clearly Separated, Bounded Next Steps (<= 3 items total) */}
                {isLastAssistant &&
                  !streaming &&
                  (m.suggested_actions.length > 0 || m.follow_ups.length > 0) &&
                  (() => {
                    const topActions = m.suggested_actions.slice(0, 1);
                    const topFollowUps = m.follow_ups.slice(0, 3 - topActions.length);
                    return (
                      <div
                        data-testid="advisor-next-steps"
                        className="pt-3 mt-2 border-t space-y-2"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      >
                        <div
                          className="text-[11px] font-medium uppercase tracking-wider"
                          style={{ color: 'var(--text-muted)' }}
                        >
                          Next steps
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {topActions.map((act) => {
                            const isAdded = Boolean(addedActionIds[act.id]);
                            return (
                              <button
                                key={act.id}
                                type="button"
                                data-testid={`suggested-action-${act.id}`}
                                disabled={act.kind === 'create_task' && isAdded}
                                onClick={() => {
                                  if (act.kind === 'navigate' && act.route) {
                                    onNavigate(resolveNavRoute(act.route));
                                  } else if (act.kind === 'create_task') {
                                    addChecklistTask.mutate({
                                      actionId: act.id,
                                      title: act.task_title || act.label,
                                      category: act.task_category,
                                    });
                                  } else if (act.kind === 'prompt' && act.prompt) {
                                    void sendMessage({ content: act.prompt });
                                  }
                                }}
                                className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors hover:opacity-90"
                                style={{
                                  borderColor: 'var(--border-subtle)',
                                  backgroundColor: 'var(--bg-surface)',
                                  color: isAdded ? 'var(--fin-gain)' : 'var(--text-primary)',
                                }}
                              >
                                <span>
                                  {act.kind === 'create_task' && isAdded ? 'Added' : act.label}
                                </span>
                                {act.kind === 'navigate' && <ArrowUpRight className="h-3 w-3" />}
                              </button>
                            );
                          })}
                          {topFollowUps.map((fu, idx) => (
                            <button
                              key={idx}
                              type="button"
                              data-testid={`advisor-followup-${idx}`}
                              disabled={isBusy}
                              onClick={() => void sendMessage({ content: fu })}
                              className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors hover:opacity-90"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              {fu}
                            </button>
                          ))}
                        </div>
                      </div>
                    );
                  })()}
              </article>
            );
          })
        )}

        {/* Live Streaming Assistant Response */}
        {streaming && (
          <article data-testid="advisor-streaming-msg" className="space-y-2 min-w-0 max-w-full">
            {!streaming.content && (
              <div className="text-xs animate-pulse" style={{ color: 'var(--text-muted)' }}>
                {streaming.phase}
              </div>
            )}
            {streaming.content && (
              <AdvisorMarkdown
                content={streaming.content}
                citations={streaming.citations}
                showCitations={false}
                isStreaming
              />
            )}
          </article>
        )}

        {/* Compact Fallback / Error Banner */}
        {showAdvisorFallbackCta && (
          <div
            data-testid="advisor-fallback-cta"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <span>
              {chatError
                ? chatError
                : 'Local AI offline — showing deterministic ledger summary.'}
            </span>
            <div className="flex items-center gap-2 shrink-0">
              {!llmDisabled && (
                <button
                  type="button"
                  data-testid="advisor-restart-retry-btn"
                  disabled={restartAndRetry.isPending || regenerateMessage.isPending}
                  onClick={() => restartAndRetry.mutate()}
                  className="rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                  style={{
                    borderColor: 'var(--brand-primary)',
                    backgroundColor: 'var(--brand-subtle)',
                    color: 'var(--brand-primary)',
                  }}
                >
                  {restartAndRetry.isPending ? 'Restarting…' : 'Restart Local AI & Retry'}
                </button>
              )}
              <button
                type="button"
                onClick={() => onNavigate('settings')}
                className="font-medium underline cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
              >
                Settings
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Elevated Minimal Rounded-2xl Composer Pill */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
        className="shrink-0 pt-2 pb-0"
      >
        {editingMsgId && (
          <div
            className="mb-1.5 flex items-center justify-between px-3 py-1 rounded-lg text-[11px]"
            style={{
              backgroundColor: 'var(--brand-subtle)',
              color: 'var(--brand-primary)',
            }}
          >
            <span>Editing message — sending will continue thread from here</span>
            <button
              type="button"
              onClick={() => {
                setEditingMsgId(null);
                setDraft('');
              }}
              className="underline cursor-pointer"
            >
              Cancel
            </button>
          </div>
        )}

        {llmDisabled && (
          <div
            data-testid="advisor-model-status"
            className="mb-1.5 flex items-center justify-between px-3 py-1 rounded-lg text-[11px]"
            style={{
              backgroundColor: 'var(--status-stale-bg)',
              color: 'var(--status-stale)',
            }}
          >
            <span>Local AI is offline — showing deterministic summaries</span>
            <button
              type="button"
              onClick={() => onNavigate('settings')}
              className="font-medium underline cursor-pointer"
            >
              Settings
            </button>
          </div>
        )}

        <div
          className="rounded-2xl border px-3 py-2 flex items-end gap-2 shadow-sm focus-within:ring-2 focus-within:ring-[var(--brand-primary)]/40 focus-within:border-[var(--brand-primary)] transition-shadow"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-surface)',
          }}
        >
          <textarea
            ref={textareaRef}
            rows={1}
            data-testid="advisor-chat-input"
            placeholder="Ask anything about your finances…"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            className="flex-1 resize-none bg-transparent text-base sm:text-sm outline-none focus:outline-none focus-visible:!outline-none leading-relaxed py-1.5"
            style={{ color: 'var(--text-primary)' }}
          />

          <div className="shrink-0">

            {streaming ? (
              <button
                type="button"
                data-testid="advisor-stop-btn"
                aria-label="Stop generating"
                onClick={handleStopStreaming}
                className="inline-flex items-center justify-center rounded-full min-h-[38px] min-w-[38px] cursor-pointer transition-opacity"
                style={{
                  backgroundColor: 'var(--text-primary)',
                  color: 'var(--bg-surface)',
                }}
              >
                <Square className="h-3.5 w-3.5 fill-current" />
              </button>
            ) : (
              <button
                type="submit"
                data-testid="advisor-send-btn"
                aria-label="Send message"
                disabled={!draft.trim() || isBusy}
                className="inline-flex items-center justify-center rounded-full min-h-[38px] min-w-[38px] cursor-pointer transition-opacity disabled:opacity-40"
                style={{
                  backgroundColor: 'var(--brand-primary)',
                  color: '#fff',
                }}
              >
                <ArrowUp className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>
      </form>

      {previewDocId && (
        <DocumentPreviewModal
          documentId={previewDocId}
          onClose={() => setPreviewDocId(null)}
        />
      )}
    </div>
  );
}
