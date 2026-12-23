import { apiRequest, ApiError, ensureCsrfToken } from '../../lib/api-client';
import { isBrowserDemoMode } from '../../lib/demo-mode';
import {
  AdvisorSendMessageResponseSchema,
  type AdvisorCitation,
  type AdvisorMessage,
  type AdvisorThread,
  type ViewScope,
} from '../../types/api';

export interface ParsedSseEvent {
  event: string;
  data: unknown;
}

export function parseSseChunk(
  buffer: string,
): { events: ParsedSseEvent[]; rest: string } {
  const normalized = buffer.replace(/\r\n/g, '\n');
  const blocks = normalized.split('\n\n');
  const rest = blocks.pop() ?? '';
  const events: ParsedSseEvent[] = [];

  for (const block of blocks) {
    if (!block.trim()) continue;
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const line of block.split('\n')) {
      if (line.startsWith(':')) continue;
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) continue;
    const rawData = dataLines.join('\n');
    try {
      events.push({ event: eventName, data: JSON.parse(rawData) });
    } catch {
      events.push({ event: eventName, data: rawData });
    }
  }

  return { events, rest };
}

export interface StreamAdvisorHandlers {
  onUserMessage?: (payload: { thread: AdvisorThread; user_message: AdvisorMessage }) => void;
  onSources?: (payload: {
    citations: AdvisorCitation[];
    context_tags: string[];
    model?: string | null;
  }) => void;
  onDelta?: (text: string) => void;
  onDone?: (payload: { thread: AdvisorThread; assistant_message: AdvisorMessage }) => void;
  onError?: (message: string) => void;
}

export async function streamAdvisorMessage(
  threadId: string,
  payload: {
    content: string;
    scope: ViewScope;
    context_preset: string;
    edit_from_message_id?: string;
  },
  handlers: StreamAdvisorHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const fallbackSend = async () => {
    const resp = await apiRequest(
      `/api/v1/advisor/threads/${encodeURIComponent(threadId)}/messages`,
      {
        method: 'POST',
        body: payload,
        schema: AdvisorSendMessageResponseSchema,
      },
    );
    handlers.onUserMessage?.({
      thread: resp.thread,
      user_message: resp.user_message,
    });
    handlers.onSources?.({
      citations: resp.assistant_message.citations,
      context_tags: resp.assistant_message.context_tags,
      model: resp.assistant_message.model_used ?? null,
    });
    handlers.onDone?.({
      thread: resp.thread,
      assistant_message: resp.assistant_message,
    });
  };

  if (isBrowserDemoMode()) {
    await fallbackSend();
    return;
  }

  let csrfToken = '';
  try {
    csrfToken = await ensureCsrfToken();
  } catch {
    // Let fetch attempt proceed or fall back cleanly
  }

  let sawDelta = false;
  let sawDone = false;
  let sawError = false;

  try {
    const res = await fetch(
      `/api/v1/advisor/threads/${encodeURIComponent(threadId)}/messages/stream`,
      {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'X-Requested-With': 'FinClient',
          ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
        },
        body: JSON.stringify(payload),
        ...(signal !== undefined ? { signal } : {}),
      },
    );

    const contentType = res.headers.get('content-type') ?? '';
    if (
      res.status === 404 ||
      res.status === 405 ||
      (res.ok && !contentType.includes('text/event-stream'))
    ) {
      await fallbackSend();
      return;
    }

    if (!res.ok) {
      let message = `Request failed (${res.status})`;
      try {
        const errBody = (await res.json()) as { detail?: string; message?: string };
        message = errBody.detail ?? errBody.message ?? message;
      } catch {
        // ignore non-json error body
      }
      throw new ApiError(res.status, 'STREAM_FAILED', message);
    }

    if (!res.body) {
      await fallbackSend();
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    const dispatch = (evt: ParsedSseEvent) => {
      const obj = (evt.data && typeof evt.data === 'object' ? evt.data : {}) as Record<
        string,
        unknown
      >;
      if (evt.event === 'user_message') {
        handlers.onUserMessage?.(
          obj as { thread: AdvisorThread; user_message: AdvisorMessage },
        );
      } else if (evt.event === 'sources') {
        handlers.onSources?.({
          citations: Array.isArray(obj['citations']) ? (obj['citations'] as AdvisorCitation[]) : [],
          context_tags: Array.isArray(obj['context_tags'])
            ? (obj['context_tags'] as string[])
            : [],
          model: (obj['model'] as string | null | undefined) ?? null,
        });
      } else if (evt.event === 'delta') {
        if (typeof obj['text'] === 'string' && obj['text'].length > 0) {
          sawDelta = true;
          handlers.onDelta?.(obj['text']);
        }
      } else if (evt.event === 'done') {
        sawDone = true;
        handlers.onDone?.(
          obj as { thread: AdvisorThread; assistant_message: AdvisorMessage },
        );
      } else if (evt.event === 'error') {
        sawError = true;
        handlers.onError?.(
          typeof obj['message'] === 'string' ? obj['message'] : 'Advisor streaming error.',
        );
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseChunk(buffer);
      buffer = parsed.rest;
      for (const evt of parsed.events) {
        dispatch(evt);
      }
    }

    if (buffer.trim()) {
      const parsed = parseSseChunk(`${buffer}\n\n`);
      for (const evt of parsed.events) {
        dispatch(evt);
      }
    }

    if (!sawDone && !sawError) {
      if (!sawDelta) {
        await fallbackSend();
      } else {
        handlers.onError?.('Stream interrupted — tap Retry');
      }
    }
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw err;
    }
    if (err instanceof ApiError) {
      throw err;
    }
    if (!sawDelta) {
      await fallbackSend();
      return;
    }
    handlers.onError?.('Stream interrupted — tap Retry');
  }
}
