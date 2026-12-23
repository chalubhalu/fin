import { create } from 'zustand';
import type { QueryClient } from '@tanstack/react-query';
import { apiRequest, ApiError } from '../lib/api-client';
import { streamAdvisorMessage } from '../features/advisor/advisorStream';
import type {
  AdvisorCitation,
  AdvisorContextPreset,
  AdvisorMessage,
  AdvisorThread,
  ViewScope,
} from '../types/api';

export interface AdvisorStreamingState {
  phase: string;
  content: string;
  citations: AdvisorCitation[];
  context_tags: string[];
  model: string | null;
}

export interface SendAdvisorMessageParams {
  threadId: string | null;
  content: string;
  scope: ViewScope;
  contextPreset: AdvisorContextPreset;
  editFromMessageId?: string | null | undefined;
}

interface AdvisorStreamStoreState {
  activeThreadId: string | null;
  streamingByThread: Record<string, AdvisorStreamingState>;
  errorByThread: Record<string, string | null>;
  setActiveThreadId: (id: string | null) => void;
  clearError: (threadId: string) => void;
  stopStream: (queryClient: QueryClient, threadId: string) => void;
  resetAll: () => void;
  sendMessage: (queryClient: QueryClient, params: SendAdvisorMessageParams) => Promise<void>;
}

/** Module-level AbortController registry — intentionally survives component unmounts. */
const abortControllers = new Map<string, AbortController>();

function omitKey<T>(record: Record<string, T>, key: string): Record<string, T> {
  if (!(key in record)) return record;
  const next = { ...record };
  delete next[key];
  return next;
}

/**
 * SEC-08: Strictly in-memory store (NO persist, NO localStorage).
 * Holds active Advisor SSE stream state across tab/workspace navigation and clears on vault lock.
 */
export const useAdvisorStreamStore = create<AdvisorStreamStoreState>((set, get) => ({
  activeThreadId: null,
  streamingByThread: {},
  errorByThread: {},

  setActiveThreadId: (id) => set({ activeThreadId: id }),

  clearError: (threadId) =>
    set((s) => ({
      errorByThread: omitKey(s.errorByThread, threadId),
    })),

  stopStream: (queryClient, threadId) => {
    const ac = abortControllers.get(threadId);
    if (ac) {
      ac.abort();
      abortControllers.delete(threadId);
    }
    const currentStream = get().streamingByThread[threadId];
    if (currentStream && currentStream.content.trim()) {
      const partialMsg: AdvisorMessage = {
        id: `stopped-${Date.now()}`,
        thread_id: threadId,
        role: 'assistant',
        content: currentStream.content,
        model_used: currentStream.model,
        context_tags: currentStream.context_tags,
        citations: currentStream.citations,
        key_metrics: [],
        suggested_actions: [],
        follow_ups: [],
        grounding_steps: [],
        created_at: new Date().toISOString(),
      };
      queryClient.setQueryData(['advisor', 'thread', threadId], (old: unknown) => {
        const current = old as
          | { thread: AdvisorThread; messages: AdvisorMessage[] }
          | undefined;
        if (!current) return old;
        return {
          thread: current.thread,
          messages: [...current.messages, partialMsg],
        };
      });
    }
    set((s) => ({
      streamingByThread: omitKey(s.streamingByThread, threadId),
    }));
  },

  resetAll: () => {
    for (const ac of abortControllers.values()) {
      ac.abort();
    }
    abortControllers.clear();
    set({
      activeThreadId: null,
      streamingByThread: {},
      errorByThread: {},
    });
  },

  sendMessage: async (queryClient, { threadId, content, scope, contextPreset, editFromMessageId }) => {
    const trimmed = content.trim();
    if (!trimmed) return;
    if (threadId && get().streamingByThread[threadId]) return;

    let targetThreadId = threadId;
    const ac = new AbortController();

    try {
      if (!targetThreadId) {
        const created = (await apiRequest('/api/v1/advisor/threads', {
          method: 'POST',
          body: {
            title: trimmed.slice(0, 60),
            scope,
            context_preset: contextPreset,
          },
        })) as { thread: AdvisorThread };
        targetThreadId = created.thread.id;
        set({ activeThreadId: targetThreadId });
      }

      if (abortControllers.has(targetThreadId)) {
        return;
      }
      abortControllers.set(targetThreadId, ac);

      const activeId = targetThreadId;
      const optimisticUserId = `optimistic-user-${Date.now()}`;
      const optimisticUser: AdvisorMessage = {
        id: optimisticUserId,
        thread_id: activeId,
        role: 'user',
        content: trimmed,
        context_tags: [],
        citations: [],
        key_metrics: [],
        suggested_actions: [],
        follow_ups: [],
        grounding_steps: [],
        created_at: new Date().toISOString(),
      };

      queryClient.setQueryData(['advisor', 'thread', activeId], (prev: unknown) => {
        const current = prev as
          | { thread?: AdvisorThread; messages?: AdvisorMessage[] }
          | undefined;
        let existingMsgs = current?.messages ?? [];
        if (editFromMessageId) {
          const cutIdx = existingMsgs.findIndex((m) => m.id === editFromMessageId);
          if (cutIdx >= 0) {
            existingMsgs = existingMsgs.slice(0, cutIdx);
          }
        }
        return {
          thread: current?.thread ?? {
            id: activeId,
            title: trimmed.slice(0, 60),
            scope,
            context_preset: contextPreset,
            message_count: existingMsgs.length + 1,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
          messages: [...existingMsgs, optimisticUser],
        };
      });

      set((s) => ({
        errorByThread: omitKey(s.errorByThread, activeId),
        streamingByThread: {
          ...s.streamingByThread,
          [activeId]: {
            phase: 'Searching vault…',
            content: '',
            citations: [],
            context_tags: [],
            model: null,
          },
        },
      }));

      await streamAdvisorMessage(
        activeId,
        {
          content: trimmed,
          scope,
          context_preset: contextPreset,
          ...(editFromMessageId ? { edit_from_message_id: editFromMessageId } : {}),
        },
        {
          onUserMessage: ({ thread, user_message }) => {
            queryClient.setQueryData(['advisor', 'thread', thread.id], (prev: unknown) => {
              const current = prev as
                | { thread: AdvisorThread; messages: AdvisorMessage[] }
                | undefined;
              const msgs = (current?.messages ?? []).map((m) =>
                m.id === optimisticUserId ? user_message : m,
              );
              return { thread, messages: msgs };
            });
          },
          onSources: ({ citations, context_tags, model }) => {
            set((s) => {
              const prev = s.streamingByThread[activeId];
              if (!prev) return s;
              return {
                streamingByThread: {
                  ...s.streamingByThread,
                  [activeId]: {
                    ...prev,
                    phase: 'Drafting…',
                    citations,
                    context_tags,
                    model: model ?? null,
                  },
                },
              };
            });
          },
          onDelta: (chunk) => {
            set((s) => {
              const prev = s.streamingByThread[activeId];
              if (!prev) return s;
              return {
                streamingByThread: {
                  ...s.streamingByThread,
                  [activeId]: {
                    ...prev,
                    phase: 'Drafting…',
                    content: `${prev.content}${chunk}`,
                  },
                },
              };
            });
          },
          onDone: ({ thread, assistant_message }) => {
            set((s) => ({
              activeThreadId: s.activeThreadId === activeId || s.activeThreadId === null ? thread.id : s.activeThreadId,
              streamingByThread: omitKey(s.streamingByThread, activeId),
            }));
            queryClient.setQueryData(['advisor', 'thread', thread.id], (prev: unknown) => {
              const current = prev as
                | { thread: AdvisorThread; messages: AdvisorMessage[] }
                | undefined;
              const existingMsgs = current?.messages ?? [];
              return {
                thread,
                messages: [...existingMsgs, assistant_message],
              };
            });
            void queryClient.invalidateQueries({ queryKey: ['advisor', 'threads'] });
          },
          onError: (errMsg) => {
            set((s) => ({
              streamingByThread: omitKey(s.streamingByThread, activeId),
              errorByThread: { ...s.errorByThread, [activeId]: errMsg },
            }));
          },
        },
        ac.signal,
      );
    } catch (err) {
      const id = targetThreadId;
      if ((err as { name?: string })?.name === 'AbortError') {
        if (id) {
          get().stopStream(queryClient, id);
        }
      } else if (id) {
        const msg = err instanceof ApiError ? err.message : 'Unable to reach local advisor.';
        set((s) => ({
          streamingByThread: omitKey(s.streamingByThread, id),
          errorByThread: { ...s.errorByThread, [id]: msg },
        }));
      }
    } finally {
      if (targetThreadId && abortControllers.get(targetThreadId) === ac) {
        abortControllers.delete(targetThreadId);
      }
    }
  },
}));
