import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Check,
  Cpu,
  FileText,
  Loader2,
  MessageSquare,
  Pencil,
  Plus,
  Send,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AdvisorPromptsResponseSchema,
  AdvisorSendMessageResponseSchema,
  AdvisorThreadDetailResponseSchema,
  AdvisorThreadsResponseSchema,
  LlmSettingsResponseSchema,
  type AdvisorContextPreset,
  type AdvisorThread,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { Button } from '../../components/ui/Button';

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
  const [draft, setDraft] = useState('');
  const [chatError, setChatError] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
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

  const messages = threadDetailQuery.data?.messages ?? [];
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages.length, sendMessage.isPending]);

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
  const prompts = promptsQuery.data?.prompts ?? [];
  const llm = llmQuery.data;
  const llmDisabled = llm?.provider === 'disabled';

  return (
    <div
      data-testid="advisor-chat-panel"
      className="grid grid-cols-1 lg:grid-cols-12 gap-4 min-h-[560px]"
    >
      {/* Left Sidebar: Conversation History & Context Controls */}
      <aside
        className="lg:col-span-4 xl:col-span-3 rounded-[14px] border p-3.5 flex flex-col gap-3"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <div className="flex items-center justify-between gap-2">
          <Button
            type="button"
            variant="primary"
            size="sm"
            data-testid="advisor-new-chat-btn"
            onClick={() => {
              setActiveThreadId(null);
              setChatError(null);
              createThread.mutate({ scope, context_preset: contextPreset });
            }}
            className="w-full justify-center"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Chat</span>
          </Button>
        </div>

        {/* Scope & Context Preset */}
        <div className="space-y-2 rounded-xl border p-2.5" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}>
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

        {/* Thread History List */}
        <div className="flex-1 space-y-1.5 overflow-y-auto max-h-[380px]">
          <div
            className="text-[11px] font-semibold uppercase tracking-wider px-1"
            style={{ color: 'var(--text-muted)' }}
          >
            History ({threads.length})
          </div>
          {threads.length === 0 ? (
            <div className="px-2 py-4 text-xs text-center" style={{ color: 'var(--text-muted)' }}>
              No conversations yet. Pick a starter question or ask anything below.
            </div>
          ) : (
            threads.map((t) => {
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

      {/* Right Chat Workspace */}
      <section
        className="lg:col-span-8 xl:col-span-9 rounded-[14px] border flex flex-col overflow-hidden"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <div className="flex-1 p-5 overflow-y-auto space-y-4 max-h-[520px]">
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
                      disabled={sendMessage.isPending}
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

          {messages.map((m) => (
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
                  className="max-w-[90%] rounded-2xl border p-4 space-y-2.5 text-xs"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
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
                    {m.model_used && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-muted)' }}
                      >
                        {m.model_used}
                      </span>
                    )}
                  </div>

                  <div className="leading-relaxed whitespace-pre-wrap" style={{ color: 'var(--text-primary)' }}>
                    {m.content}
                  </div>

                  {m.citations.length > 0 && (
                    <div className="pt-1 flex flex-wrap gap-1.5">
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
                  )}
                </div>
              )}
            </div>
          ))}

          {sendMessage.isPending && (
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
              <span>Thinking locally with Gemma 4…</span>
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
            className="flex-1 resize-none rounded-xl border px-3 py-2 text-xs"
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
            disabled={!draft.trim() || sendMessage.isPending}
          >
            <Send className="h-3.5 w-3.5" />
            <span>Send</span>
          </Button>
        </form>
      </section>

      <DocumentPreviewModal
        documentId={previewDocId}
        onClose={() => setPreviewDocId(null)}
      />
    </div>
  );
}
