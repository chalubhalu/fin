import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AdvisorPage } from '../AdvisorPage';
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
});
