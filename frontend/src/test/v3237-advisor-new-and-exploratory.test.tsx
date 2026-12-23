import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { keepPreviousData, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AdvisorChatPanel } from '../features/advisor/AdvisorChatPanel';
import { useUiStore } from '../stores/ui-store';

describe('v3.23.7 AdvisorChatPanel + New with global keepPreviousData & internal scroll', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ scope: 'household', pendingAdvisorPrompt: null });
  });

  it('clears previous thread messages and title immediately on + New even with global keepPreviousData, and never calls scrollIntoView', async () => {
    const scrollIntoViewSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoViewSpy;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/advisor/prompts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            prompts: [
              { id: 'p-1', label: 'Tax Check', prompt: 'Check my taxes', category: 'tax' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/llm')) {
        return new Response(
          JSON.stringify({
            provider: 'ollama',
            model: 'qwen3.5:35b',
            available: true,
            status: 'ready',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      const threadObj = {
        id: 'thread-1',
        title: 'Previous Portfolio Chat',
        scope: 'household',
        context_preset: 'general',
        message_count: 2,
        created_at: '2026-12-22T10:00:00Z',
        updated_at: '2026-12-22T10:05:00Z',
      };
      if (url.includes('/api/v1/advisor/threads/thread-1')) {
        return new Response(
          JSON.stringify({
            thread: threadObj,
            messages: [
              {
                id: 'msg-1',
                thread_id: 'thread-1',
                role: 'user',
                content: 'How is my allocation looking?',
                created_at: '2026-12-22T10:00:00Z',
              },
              {
                id: 'msg-2',
                thread_id: 'thread-1',
                role: 'assistant',
                content: 'Your equity allocation is well diversified.',
                model_used: 'qwen3.5:35b',
                created_at: '2026-12-22T10:00:05Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/advisor/threads')) {
        return new Response(
          JSON.stringify({
            threads: [threadObj],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    // Match App.tsx global QueryClient defaultOptions
    const qc = new QueryClient({
      defaultOptions: {
        queries: {
          placeholderData: keepPreviousData,
          retry: false,
        },
      },
    });

    try {
      render(
        <QueryClientProvider client={qc}>
          <AdvisorChatPanel scope="household" onNavigate={() => {}} />
        </QueryClientProvider>,
      );

      // Auto-resumes thread-1
      await screen.findByText('Your equity allocation is well diversified.');
      expect(screen.getByText('Previous Portfolio Chat')).toBeInTheDocument();
      expect(scrollIntoViewSpy).not.toHaveBeenCalled();

      // Click + New
      fireEvent.click(screen.getByTestId('advisor-header-new-btn'));

      // Immediately clears previous messages and shows New Conversation + Ask about your money
      expect(screen.queryByText('Your equity allocation is well diversified.')).toBeNull();
      expect(screen.getByText('New Conversation')).toBeInTheDocument();
      expect(screen.getByText('Ask about your money')).toBeInTheDocument();
      expect(scrollIntoViewSpy).not.toHaveBeenCalled();
    } finally {
      qc.clear();
    }
  });
});
