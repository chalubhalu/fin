import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AdvisorPage } from '../AdvisorPage';
import { VaultAskBar } from '../../../components/ui/VaultAskBar';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.22.0 HNW Advisor Positioning Ladder & Learning Hub', () => {
  it('renders Top 0.5%/0.1%/0.01% HNW ladder, masks dollar amounts in privacyMode, and expands learning modules', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const onNavigate = vi.fn();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/advisor/recommendations')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            generated_at: '2026-11-29T00:00:00Z',
            disclaimer: 'Read-only local analysis.',
            health_score: 91,
            health_grade: 'Strong',
            health_pillars: [],
            hnw_positioning: {
              age_bracket: '35-44',
              net_worth_minor: 1250000000,
              top_pct_label: 'Top 0.1%',
              hnw_tier: 'VHNW ($5M+)',
              next_tier_label: 'Top 0.01% ($30M+)',
              next_tier_threshold_minor: 3000000000,
              gap_to_next_tier_minor: 1750000000,
              ladder: [
                { key: 'p50', label: 'Median (50th)', threshold_minor: 13500000, reached: true },
                { key: 'p99', label: 'Top 1%', threshold_minor: 450000000, reached: true },
                { key: 'p99_5', label: 'Top 0.5%', threshold_minor: 750000000, reached: true },
                { key: 'p99_9', label: 'Top 0.1%', threshold_minor: 1200000000, reached: true },
                { key: 'p99_99', label: 'Top 0.01%', threshold_minor: 3000000000, reached: false },
              ],
            },
            learning_modules: [
              {
                id: 'mod-daf',
                title: 'Donor-Advised Funds vs. Cash Gifting',
                category: 'Tax Optimization',
                summary: 'Donate appreciated RSU lots directly to avoid capital gains and itemize.',
                relevance_note: 'High relevance: single-stock concentration > 15%',
                takeaways: [
                  'Gift lowest-basis long-term lots held > 12 months.',
                  'Bunch 2–3 years of charitable giving above the standard deduction.',
                ],
              },
            ],
            summary_counts: { high: 1, medium: 0, low: 0 },
            recommendations: [
              {
                id: 'rec-conc',
                pillar: 'portfolio',
                severity: 'high',
                title: 'Single-Stock Concentration > 15%',
                rationale: 'Consider a 10b5-1 diversification schedule or Exchange Fund.',
                impact_estimate: 'Reduces idiosyncratic drawdown risk',
                action_label: 'Review Portfolio',
                action_url: '/portfolio',
                dismissed: false,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/documents/ask')) {
        return new Response(JSON.stringify({ query: '', hits: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AdvisorPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      // Switch to 4-Pillar Insights tab (AI Chat is default)
      fireEvent.click(screen.getByRole('radio', { name: '4-Pillar Insights' }));

      const ladderCard = await screen.findByTestId('hnw-positioning-card');
      expect(screen.getByTestId('hnw-tier-badge')).toHaveTextContent('VHNW ($5M+)');
      expect(screen.getByTestId('hnw-top-pct-badge')).toHaveTextContent('Top 0.1%');
      expect(ladderCard).toHaveTextContent('Top 0.5%');
      expect(ladderCard).toHaveTextContent('Top 0.01%');
      expect(ladderCard).toHaveTextContent('$17,500,000');

      // Privacy Mode masks ladder thresholds and gap
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(ladderCard).toHaveTextContent('$•••,•••');
      expect(ladderCard).not.toHaveTextContent('$17,500,000');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });

      // Expand learning module
      const hub = screen.getByTestId('advisor-learning-hub');
      expect(hub).toHaveTextContent('Donor-Advised Funds vs. Cash Gifting');
      expect(screen.queryByTestId('learning-module-takeaways-mod-daf')).toBeNull();
      fireEvent.click(screen.getByTestId('learning-module-toggle-mod-daf'));
      const takeaways = await screen.findByTestId('learning-module-takeaways-mod-daf');
      expect(takeaways).toHaveTextContent('Gift lowest-basis long-term lots held > 12 months.');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('supports starter questions, multi-turn chat, switching/renaming/deleting threads, and updated VaultAskBar copy', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const onNavigate = vi.fn();
    let threads: Array<{
      id: string;
      title: string;
      scope: string;
      context_preset: string;
      message_count: number;
      last_message_preview: string | null;
      created_at: string;
      updated_at: string;
    }> = [
      {
        id: 't-hist-1',
        title: 'Existing Tax Thread',
        scope: 'household',
        context_preset: 'tax',
        message_count: 2,
        last_message_preview: 'Safe harbor looks solid.',
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:01:00Z',
      },
    ];
    const messagesByThread: Record<string, unknown[]> = {
      't-hist-1': [
        {
          id: 'm-h1',
          thread_id: 't-hist-1',
          role: 'user',
          content: 'Check my safe harbor',
          model_used: null,
          provider_used: null,
          context_tags: ['Taxes'],
          citations: [],
          created_at: '2026-12-01T10:00:00Z',
        },
        {
          id: 'm-h2',
          thread_id: 't-hist-1',
          role: 'assistant',
          content: 'Safe harbor looks solid.',
          model_used: 'gemma4:e4b',
          provider_used: 'ollama',
          context_tags: ['Taxes'],
          citations: [],
          created_at: '2026-12-01T10:01:00Z',
        },
      ],
    };

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/llm')) {
        return new Response(
          JSON.stringify({
            provider: 'ollama',
            base_url: 'http://127.0.0.1:11434',
            model: 'gemma4:e4b',
            default_model: 'gemma4:e4b',
            timeout_seconds: 15,
            recommended_models: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/advisor/prompts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            prompts: [
              {
                id: 'p-1',
                title: 'Runway Check',
                prompt: 'How many months of runway do we have?',
                context_preset: 'all',
                category: 'Overview',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/advisor/threads') && method === 'GET') {
        return new Response(JSON.stringify({ threads }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/advisor/threads') && method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}')) as { title?: string; context_preset?: string };
        const created = {
          id: 't-new-1',
          title: body.title ?? 'New Chat',
          scope: 'household',
          context_preset: body.context_preset ?? 'all',
          message_count: 0,
          last_message_preview: null,
          created_at: '2026-12-05T12:00:00Z',
          updated_at: '2026-12-05T12:00:00Z',
        };
        threads = [created, ...threads];
        messagesByThread[created.id] = [];
        return new Response(JSON.stringify({ thread: created }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/messages') && method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}')) as { content: string };
        const tid = url.split('/threads/')[1]!.split('/messages')[0]!;
        const userMsg = {
          id: `u-${Date.now()}`,
          thread_id: tid,
          role: 'user',
          content: body.content,
          model_used: null,
          provider_used: null,
          context_tags: ['Net Worth'],
          citations: [],
          created_at: '2026-12-05T12:00:01Z',
        };
        const assistantMsg = {
          id: `a-${Date.now()}`,
          thread_id: tid,
          role: 'assistant',
          content: `Local Gemma 4 answer for: ${body.content}`,
          model_used: 'gemma4:e4b',
          provider_used: 'ollama',
          context_tags: ['Net Worth'],
          citations: [],
          created_at: '2026-12-05T12:00:02Z',
        };
        messagesByThread[tid] = [...(messagesByThread[tid] ?? []), userMsg, assistantMsg];
        const t = threads.find((x) => x.id === tid)!;
        const updated = { ...t, message_count: messagesByThread[tid]!.length };
        threads = threads.map((x) => (x.id === tid ? updated : x));
        return new Response(
          JSON.stringify({ thread: updated, user_message: userMsg, assistant_message: assistantMsg }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/advisor/threads/') && method === 'GET') {
        const tid = url.split('/threads/')[1]!;
        const thread = threads.find((x) => x.id === tid)!;
        return new Response(
          JSON.stringify({ thread, messages: messagesByThread[tid] ?? [] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/advisor/threads/') && method === 'PATCH') {
        const tid = url.split('/threads/')[1]!;
        const body = JSON.parse(String(init?.body ?? '{}')) as { title: string };
        threads = threads.map((x) => (x.id === tid ? { ...x, title: body.title } : x));
        return new Response(JSON.stringify({ thread: threads.find((x) => x.id === tid) }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/advisor/threads/') && method === 'DELETE') {
        const tid = url.split('/threads/')[1]!;
        threads = threads.filter((x) => x.id !== tid);
        return new Response(JSON.stringify({ deleted: true, id: tid }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AdvisorPage onNavigate={onNavigate} />
          <VaultAskBar scope="household" />
        </QueryClientProvider>,
      );

      // VaultAskBar updated copy
      expect(
        screen.getByText('100% local encrypted search & Gemma 4 synthesis — zero cloud LLM calls'),
      ).toBeInTheDocument();

      // Starter prompt click creates thread & sends prompt
      const starterBtn = await screen.findByTestId('starter-prompt-p-1');
      fireEvent.click(starterBtn);
      expect(
        await screen.findByText('Local Gemma 4 answer for: How many months of runway do we have?'),
      ).toBeInTheDocument();

      // Switch to existing historical thread
      fireEvent.click(screen.getByText('Existing Tax Thread'));
      expect(await screen.findByText('Safe harbor looks solid.')).toBeInTheDocument();

      // Rename historical thread
      fireEvent.click(screen.getByTestId('rename-thread-t-hist-1'));
      const renameInput = screen.getByLabelText('Rename thread Existing Tax Thread');
      fireEvent.change(renameInput, { target: { value: 'Renamed Tax Chat' } });
      fireEvent.click(screen.getByLabelText('Save thread title'));
      expect(await screen.findByText('Renamed Tax Chat')).toBeInTheDocument();

      // Delete historical thread
      fireEvent.click(screen.getByTestId('delete-thread-t-hist-1'));
      await waitFor(() => {
        expect(screen.queryByText('Renamed Tax Chat')).toBeNull();
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
