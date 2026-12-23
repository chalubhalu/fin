import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AdvisorPage } from '../AdvisorPage';
import { AdvisorMarkdown } from '../AdvisorMarkdown';
import { VaultAskBar } from '../../../components/ui/VaultAskBar';
import { useUiStore } from '../../../stores/ui-store';
import { useAdvisorStreamStore } from '../../../stores/advisor-stream-store';

describe('v2.22.0 HNW Advisor Positioning Ladder & Learning Hub', () => {
  beforeEach(() => {
    useAdvisorStreamStore.getState().resetAll();
  });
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

      // Switch to Insights tab (Chat is default)
      fireEvent.click(screen.getByRole('radio', { name: 'Insights' }));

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
          content: [
            '### Safe Harbor Table',
            '',
            '| Jurisdiction | Status |',
            '| --- | --- |',
            '| Federal | Covered |',
          ].join('\n'),
          model_used: 'gemma4:e4b',
          provider_used: 'ollama',
          context_tags: ['Taxes'],
          key_metrics: [{ label: 'Safe Harbor', value: '110%', tone: 'positive' }],
          suggested_actions: [
            {
              id: 'act-add-1',
              label: 'Verify Q4 Payment',
              kind: 'create_task',
              task_title: 'Verify Q4 estimated tax payment',
              task_category: 'tax',
            },
          ],
          follow_ups: ['What if I adjust my W-4?'],
          grounding_steps: [{ label: 'Tax Profile', detail: 'Checked 2025 Form 540' }],
          citations: [],
          created_at: '2026-12-01T10:01:00Z',
        },
      ],
    };
    const checklistPosts: Array<{ url: string; body: unknown }> = [];
    let regenerateCalls = 0;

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
      if (url.includes('/api/v1/checklist/custom') && method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}'));
        checklistPosts.push({ url, body });
        return new Response(JSON.stringify({ ok: true, id: 'custom-1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/checklist')) {
        return new Response(
          JSON.stringify({
            year: 2026,
            pending_count: 1,
            items: [
              {
                task_key: 'task-1',
                title: 'Confirm Q4 withholding',
                status: 'pending',
                category: 'tax',
                task_type: 'verify',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/actions/pending')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            actions: [
              {
                id: 'pa-1',
                kind: 'clarification',
                severity: 'high',
                title: 'Review RSU Vesting Schedule',
                description: 'Confirm Q4 vesting tax withholding.',
                cta_label: 'Review',
                action_route: '/tax',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/regenerate') && method === 'POST') {
        regenerateCalls += 1;
        const tid = url.split('/threads/')[1]!.split('/regenerate')[0]!;
        const regenMsg = {
          id: `regen-${regenerateCalls}`,
          thread_id: tid,
          role: 'assistant',
          content: '### Regenerated Summary\n\nUpdated local analysis.',
          model_used: 'gemma4:e4b',
          provider_used: 'ollama',
          context_tags: ['Regenerated'],
          key_metrics: [],
          suggested_actions: [],
          follow_ups: [],
          grounding_steps: [],
          citations: [],
          created_at: '2026-12-05T12:05:00Z',
        };
        const t = threads.find((x) => x.id === tid)!;
        return new Response(JSON.stringify({ thread: t, assistant_message: regenMsg }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/messages/stream') && method === 'POST') {
        return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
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
          key_metrics: [],
          suggested_actions: [],
          follow_ups: ['Tell me more about tax optimization'],
          grounding_steps: [],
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

      // Monothread auto-resumes latest thread ('Existing Tax Thread') on mount; clicking + New resets to empty state
      expect(await screen.findByText('Safe Harbor Table')).toBeInTheDocument();
      fireEvent.click(screen.getByTestId('advisor-header-new-btn'));

      // Starter prompt click creates thread & sends prompt
      const starterBtn = await screen.findByTestId('advisor-starter-p-1');
      fireEvent.click(starterBtn);
      expect(
        await screen.findByText('Local Gemma 4 answer for: How many months of runway do we have?'),
      ).toBeInTheDocument();

      // Open History drawer and switch to existing historical thread: renders GFM table and Add to Checklist
      fireEvent.click(screen.getByTestId('advisor-history-toggle'));
      const historyDrawer = await screen.findByTestId('advisor-history-drawer');
      fireEvent.click(within(historyDrawer).getByText('Existing Tax Thread'));
      expect(await screen.findByText('Safe Harbor Table')).toBeInTheDocument();
      expect(screen.getByRole('table')).toHaveTextContent('Federal');

      // Click + Add to Checklist suggested action
      fireEvent.click(screen.getByTestId('suggested-action-act-add-1'));
      await waitFor(() => {
        expect(checklistPosts).toHaveLength(1);
        expect(screen.getByTestId('suggested-action-act-add-1')).toHaveTextContent('Added');
      });

      // Click follow-up chip
      fireEvent.click(screen.getByTestId('advisor-followup-0'));
      expect(
        await screen.findByText('Local Gemma 4 answer for: What if I adjust my W-4?'),
      ).toBeInTheDocument();

      // v3.15.2: Regenerate button is removed
      expect(screen.queryByTestId('advisor-regenerate-btn')).toBeNull();
      expect(regenerateCalls).toBe(0);

      // Open Tasks drawer and verify checklist task & Ask Gemma button
      fireEvent.click(screen.getByTestId('advisor-rail-toggle'));
      expect(await screen.findByTestId('rail-task-task-1')).toHaveTextContent('Confirm Q4 withholding');
      fireEvent.click(screen.getByTestId('ask-gemma-pa-1'));
      expect(
        await screen.findByText(/Local Gemma 4 answer for: Analyze this priority/),
      ).toBeInTheDocument();

      // Re-open History drawer, rename and delete historical thread
      fireEvent.click(screen.getByTestId('advisor-history-toggle'));
      fireEvent.click(await screen.findByTestId('rename-thread-t-hist-1'));
      const renameInput = screen.getByLabelText('Rename thread Existing Tax Thread');
      fireEvent.change(renameInput, { target: { value: 'Renamed Tax Chat' } });
      fireEvent.click(screen.getByLabelText('Save thread title'));
      const renamedMatches = await screen.findAllByText('Renamed Tax Chat');
      expect(renamedMatches.length).toBeGreaterThan(0);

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

  it('shows Restart Local AI & Retry CTA when assistant falls back without model_used', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const onNavigate = vi.fn();
    let restartCalled = 0;
    let regenCalled = 0;

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/llm/restart')) {
        restartCalled += 1;
        return new Response(
          JSON.stringify({
            restarted: true,
            message: 'Restarted',
            status: { reachable: true, inference_ok: true },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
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
        return new Response(JSON.stringify({ scope: 'household', prompts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/advisor/threads')) {
        return new Response(
          JSON.stringify({
            threads: [
              {
                id: 't-fb-1',
                title: 'Fallback Thread',
                scope: 'household',
                context_preset: 'all',
                message_count: 2,
                last_message_preview: 'Deterministic summary',
                created_at: '2026-12-20T10:00:00Z',
                updated_at: '2026-12-20T10:01:00Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/regenerate')) {
        regenCalled += 1;
        return new Response(
          JSON.stringify({
            thread: {
              id: 't-fb-1',
              title: 'Fallback Thread',
              scope: 'household',
              context_preset: 'all',
              message_count: 2,
              last_message_preview: 'Recovered Gemma 4 response',
              created_at: '2026-12-20T10:00:00Z',
              updated_at: '2026-12-20T10:02:00Z',
            },
            assistant_message: {
              id: 'm-rec-1',
              thread_id: 't-fb-1',
              role: 'assistant',
              content: 'Recovered Gemma 4 response',
              model_used: 'gemma4:e4b',
              provider_used: 'ollama',
              context_tags: ['Net Worth'],
              citations: [],
              created_at: '2026-12-20T10:02:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/advisor/threads/t-fb-1')) {
        return new Response(
          JSON.stringify({
            thread: {
              id: 't-fb-1',
              title: 'Fallback Thread',
              scope: 'household',
              context_preset: 'all',
              message_count: 2,
              last_message_preview: 'Deterministic summary',
              created_at: '2026-12-20T10:00:00Z',
              updated_at: '2026-12-20T10:01:00Z',
            },
            messages: [
              {
                id: 'm-u1',
                thread_id: 't-fb-1',
                role: 'user',
                content: 'Summarize net worth',
                model_used: null,
                provider_used: null,
                context_tags: [],
                citations: [],
                created_at: '2026-12-20T10:00:00Z',
              },
              {
                id: 'm-a1',
                thread_id: 't-fb-1',
                role: 'assistant',
                content: 'Deterministic summary',
                model_used: null,
                provider_used: null,
                context_tags: ['Deterministic'],
                citations: [],
                created_at: '2026-12-20T10:01:00Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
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

      fireEvent.click(screen.getByTestId('advisor-history-toggle'));
      fireEvent.click(await screen.findByText('Fallback Thread'));
      const restartRetryBtn = await screen.findByTestId('advisor-restart-retry-btn');
      fireEvent.click(restartRetryBtn);

      await waitFor(() => {
        expect(restartCalled).toBe(1);
        expect(regenCalled).toBe(1);
        expect(screen.getByText('Recovered Gemma 4 response')).toBeInTheDocument();
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('supports SSE streaming, Stop button, interactive inline [1]/[2] citations, and user Edit/continue', async () => {
    const onNavigate = vi.fn();
    let lastStreamBody: Record<string, unknown> | null = null;
    let streamCount = 0;

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'csrf-test' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/advisor/threads') && method === 'POST') {
        return new Response(
          JSON.stringify({
            thread: {
              id: 't-sse-1',
              title: 'SSE Thread',
              scope: 'household',
              context_preset: 'all',
              message_count: 0,
              created_at: '2026-12-20T10:00:00Z',
              updated_at: '2026-12-20T10:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/messages/stream') && method === 'POST') {
        streamCount += 1;
        lastStreamBody = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        const ssePayload = [
          `event: user_message\ndata: ${JSON.stringify({
            thread: {
              id: 't-sse-1',
              title: 'SSE Thread',
              scope: 'household',
              context_preset: 'all',
              message_count: 2,
              created_at: '2026-12-20T10:00:00Z',
              updated_at: '2026-12-20T10:01:00Z',
            },
            user_message: {
              id: `u-sse-${streamCount}`,
              thread_id: 't-sse-1',
              role: 'user',
              content: String(lastStreamBody['content'] ?? ''),
              context_tags: [],
              citations: [],
              key_metrics: [],
              suggested_actions: [
                {
                  id: 'act-nav-1',
                  label: 'Open Tax Center',
                  kind: 'navigate',
                  route: '/tax',
                },
                {
                  id: 'act-nav-2',
                  label: 'Open Portfolio',
                  kind: 'navigate',
                  route: '/portfolio',
                },
              ],
              follow_ups: [
                'Compare VTI vs VXUS weight',
                'Check 2026 safe harbor gap',
                'Review Q4 withholding',
              ],
              grounding_steps: [],
              created_at: '2026-12-20T10:00:00Z',
            },
          })}\n\n`,
          `event: sources\ndata: ${JSON.stringify({
            citations: [
              {
                index: 1,
                source_kind: 'ledger',
                document_id: null,
                title: 'Portfolio Holdings',
                section_label: '8 holdings',
                snippet: 'VTI $240,000 (60%)',
                route: '/portfolio',
              },
              {
                index: 2,
                source_kind: 'document',
                document_id: 'doc-w2-2025',
                title: 'W-2 2025',
                section_label: 'Box 1',
                snippet: 'Wages $320,000',
                route: '/documents',
              },
            ],
            context_tags: ['Portfolio'],
            model: 'gemma4:e4b',
          })}\n\n`,
          `event: delta\ndata: ${JSON.stringify({ text: 'Your VTI stake is $240,000 [1] and W-2 wages are $320,000 [2].' })}\n\n`,
          `event: done\ndata: ${JSON.stringify({
            thread: {
              id: 't-sse-1',
              title: 'SSE Thread',
              scope: 'household',
              context_preset: 'all',
              message_count: 2,
              created_at: '2026-12-20T10:00:00Z',
              updated_at: '2026-12-20T10:01:00Z',
            },
            assistant_message: {
              id: `a-sse-${streamCount}`,
              thread_id: 't-sse-1',
              role: 'assistant',
              content: 'Your VTI stake is $240,000 [1] and W-2 wages are $320,000 [2].',
              model_used: 'gemma4:e4b',
              provider_used: 'ollama',
              context_tags: ['Portfolio'],
              citations: [
                {
                  index: 1,
                  source_kind: 'ledger',
                  document_id: null,
                  title: 'Portfolio Holdings',
                  section_label: '8 holdings',
                  snippet: 'VTI $240,000 (60%)',
                  route: '/portfolio',
                },
                {
                  index: 2,
                  source_kind: 'document',
                  document_id: 'doc-w2-2025',
                  title: 'W-2 2025',
                  section_label: 'Box 1',
                  snippet: 'Wages $320,000',
                  route: '/documents',
                },
              ],
              key_metrics: [],
              suggested_actions: [
                {
                  id: 'act-nav-1',
                  label: 'Open Tax Center',
                  kind: 'navigate',
                  route: '/tax',
                },
                {
                  id: 'act-nav-2',
                  label: 'Open Portfolio',
                  kind: 'navigate',
                  route: '/portfolio',
                },
              ],
              follow_ups: [
                'Compare VTI vs VXUS weight',
                'Check 2026 safe harbor gap',
                'Review Q4 withholding',
              ],
              grounding_steps: [],
              created_at: '2026-12-20T10:01:00Z',
            },
          })}\n\n`,
        ].join('');

        const encoder = new TextEncoder();
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(encoder.encode(ssePayload));
            controller.close();
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      if (url.endsWith('/api/v1/advisor/threads')) {
        return new Response(JSON.stringify({ threads: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/advisor/prompts')) {
        return new Response(JSON.stringify({ prompts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/llm')) {
        return new Response(
          JSON.stringify({ provider: 'ollama', model: 'gemma4:e4b', base_url: 'http://localhost:11434', status: 'ready' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/documents/doc-w2-2025')) {
        return new Response(
          JSON.stringify({
            document: {
              id: 'doc-w2-2025',
              title: 'W-2 2025',
              category: 'tax',
              document_date: '2026-01-31',
              version_number: 1,
              mime_type: 'text/plain',
              extracted_text: 'Wages $320,000',
              user_notes: null,
              created_at: '2026-01-31T10:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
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

      expect(await screen.findByText('Ask about your money')).toBeInTheDocument();

      const input = screen.getByTestId('advisor-chat-input');
      expect(screen.queryByTestId('advisor-focus-select')).toBeNull();
      expect(input.className).toContain('focus-visible:!outline-none');
      const composerForm = input.closest('form');
      expect(composerForm?.className).toContain('shrink-0 pt-2 pb-0');
      fireEvent.change(input, { target: { value: 'Check my VTI and W-2' } });
      fireEvent.click(screen.getByTestId('advisor-send-btn'));

      // v3.15.2: Sources, model name, and inline citations are hidden by default
      const sourcesToggle = await screen.findByTestId('advisor-sources-toggle');
      expect(sourcesToggle).toHaveAttribute('aria-expanded', 'false');
      expect(screen.queryByTestId('advisor-source-strip')).toBeNull();
      expect(screen.queryByTestId('inline-citation-1')).toBeNull();
      expect(screen.queryByText(/gemma4:e4b/)).toBeNull();
      expect(screen.queryByTestId('advisor-regenerate-btn')).toBeNull();

      // Next steps section is clearly separated and capped at <= 3 items
      const nextSteps = screen.getByTestId('advisor-next-steps');
      expect(nextSteps).toHaveTextContent('Next steps');
      const nextStepButtons = nextSteps.querySelectorAll('button');
      expect(nextStepButtons.length).toBeGreaterThan(0);
      expect(nextStepButtons.length).toBeLessThanOrEqual(3);

      // Expanding Sources reveals source strip, model name, and inline citations [1] & [2]
      fireEvent.click(sourcesToggle);
      expect(sourcesToggle).toHaveAttribute('aria-expanded', 'true');
      expect(screen.getByTestId('advisor-source-strip')).toHaveTextContent('Portfolio Holdings');
      expect(screen.getByText('Model: gemma4:e4b')).toBeInTheDocument();

      // Inline citation [1] opens Live Ledger popover and navigates
      const cite1 = await screen.findByTestId('inline-citation-1');
      fireEvent.click(cite1);
      expect(screen.getByTestId('advisor-citation-popover')).toHaveTextContent('Live Ledger');
      fireEvent.click(screen.getByTestId('citation-open-route'));
      expect(onNavigate).toHaveBeenCalledWith('portfolio');

      // Inline citation [2] opens Vault Doc popover
      fireEvent.click(screen.getByTestId('inline-citation-2'));
      expect(screen.getByTestId('advisor-citation-popover')).toHaveTextContent('Vault Doc');
      expect(screen.getByTestId('citation-open-document')).toBeInTheDocument();

      // Edit user message and re-send with edit_from_message_id
      fireEvent.click(screen.getByTestId('edit-msg-u-sse-1'));
      fireEvent.change(screen.getByTestId('advisor-chat-input'), {
        target: { value: 'Edited question about VTI' },
      });
      fireEvent.click(screen.getByTestId('advisor-send-btn'));

      await waitFor(() => {
        expect(lastStreamBody?.['edit_from_message_id']).toBe('u-sse-1');
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v3.16.1: AdvisorMarkdown strips hidden citation tags and collapses ", ." / "; ." punctuation artifacts', () => {
    const { container } = render(
      <AdvisorMarkdown
        content="Check your account balance, [1]. Also review withholding; [1, 2]."
        citations={[
          {
            index: 1,
            source_kind: 'ledger',
            document_id: null,
            title: 'Checking',
            section_label: 'Balance',
            snippet: '$10,000',
            route: '/accounts',
          },
          {
            index: 2,
            source_kind: 'ledger',
            document_id: null,
            title: 'Taxes',
            section_label: 'Withholding',
            snippet: '$25,000',
            route: '/tax',
          },
        ]}
        showCitations={false}
      />,
    );

    expect(container).toHaveTextContent('Check your account balance. Also review withholding.');
    expect(container.textContent).not.toContain(',.');
    expect(container.textContent).not.toContain('.;');
    expect(container.textContent).not.toContain(';.');
  });

  it('v3.22.1: unmounting AdvisorChatPanel mid-stream does NOT abort stream and remounting shows completed answer', async () => {
    const { useAdvisorStreamStore } = await import('../../../stores/advisor-stream-store');
    const { AdvisorChatPanel } = await import('../AdvisorChatPanel');
    useAdvisorStreamStore.getState().resetAll();

    let streamController: ReadableStreamDefaultController<Uint8Array> | null = null;
    const encoder = new TextEncoder();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'tok' }), {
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
        return new Response(JSON.stringify({ scope: 'household', prompts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/advisor/threads')) {
        return new Response(
          JSON.stringify({
            threads: [
              {
                id: 'thread-persist-1',
                scope: 'household',
                title: 'Tax Q',
                context_preset: 'all',
                message_count: 1,
                created_at: '2026-12-22T00:00:00Z',
                updated_at: '2026-12-22T00:00:00Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/advisor/threads/thread-persist-1')) {
        return new Response(
          JSON.stringify({
            thread: {
              id: 'thread-persist-1',
              scope: 'household',
              title: 'Tax Q',
              context_preset: 'all',
              message_count: 2,
              created_at: '2026-12-22T00:00:00Z',
              updated_at: '2026-12-22T00:00:00Z',
            },
            messages: [
              {
                id: 'u-1',
                thread_id: 'thread-persist-1',
                role: 'user',
                content: 'How are my taxes?',
                context_tags: [],
                citations: [],
                key_metrics: [],
                suggested_actions: [],
                follow_ups: [],
                grounding_steps: [],
                created_at: '2026-12-22T00:00:00Z',
              },
              {
                id: 'a-1',
                thread_id: 'thread-persist-1',
                role: 'assistant',
                content: 'Completed background answer!',
                model_used: 'gemma4:e4b',
                context_tags: [],
                citations: [],
                key_metrics: [],
                suggested_actions: [],
                follow_ups: [],
                grounding_steps: [],
                created_at: '2026-12-22T00:00:01Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/messages/stream')) {
        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            streamController = controller;
            controller.enqueue(
              encoder.encode('event: delta\ndata: {"text":"Partial "}\n\n'),
            );
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      useAdvisorStreamStore.getState().setActiveThreadId('thread-persist-1');
      const { unmount } = render(
        <QueryClientProvider client={qc}>
          <AdvisorChatPanel scope="household" onNavigate={vi.fn()} />
        </QueryClientProvider>,
      );

      // Start streaming via store (same action AdvisorChatPanel calls)
      const sendPromise = useAdvisorStreamStore.getState().sendMessage(qc, {
        threadId: 'thread-persist-1',
        content: 'How are my taxes?',
        scope: 'household',
        contextPreset: 'all',
      });

      await waitFor(() => {
        expect(useAdvisorStreamStore.getState().streamingByThread['thread-persist-1']?.content).toBe(
          'Partial ',
        );
      });

      // Unmount AdvisorChatPanel mid-stream (simulating tab switch)
      unmount();

      // Stream continues receiving deltas and finishes while unmounted!
      expect(streamController).not.toBeNull();
      streamController!.enqueue(
        encoder.encode('event: delta\ndata: {"text":"token"}\n\n'),
      );
      await waitFor(() => {
        expect(useAdvisorStreamStore.getState().streamingByThread['thread-persist-1']?.content).toBe(
          'Partial token',
        );
      });

      streamController!.enqueue(
        encoder.encode(
          `event: done\ndata: ${JSON.stringify({
            thread: {
              id: 'thread-persist-1',
              scope: 'household',
              title: 'Tax Q',
              context_preset: 'all',
              message_count: 2,
              created_at: '2026-12-22T00:00:00Z',
              updated_at: '2026-12-22T00:00:01Z',
            },
            assistant_message: {
              id: 'a-1',
              thread_id: 'thread-persist-1',
              role: 'assistant',
              content: 'Completed background answer!',
              model_used: 'gemma4:e4b',
              context_tags: [],
              citations: [],
              key_metrics: [],
              suggested_actions: [],
              follow_ups: [],
              grounding_steps: [],
              created_at: '2026-12-22T00:00:01Z',
            },
          })}\n\n`,
        ),
      );
      streamController!.close();
      await sendPromise;

      // Remount AdvisorChatPanel and verify completed answer is rendered!
      render(
        <QueryClientProvider client={qc}>
          <AdvisorChatPanel scope="household" onNavigate={vi.fn()} />
        </QueryClientProvider>,
      );
      expect(await screen.findByText('Completed background answer!')).toBeInTheDocument();
    } finally {
      useAdvisorStreamStore.getState().resetAll();
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
