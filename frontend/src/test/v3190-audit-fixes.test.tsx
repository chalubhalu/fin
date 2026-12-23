import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { FederalStateTaxCard } from '../components/widgets/FederalStateTaxCard';
import { scorePassphrase } from '../features/vault/VaultGate';
import { streamAdvisorMessage } from '../features/advisor/advisorStream';
import { handleDemoApiRequest } from '../lib/demo-api';
import { buildTaxEstimate } from '../lib/demo/state';

describe('v3.19.0 Audit Fixes', () => {
  it('FederalStateTaxCard computes effective rate over AGI, labels Estimated refund when < 0, and separates YTD vs Projected taxes paid', () => {
    const estimate2025 = buildTaxEstimate(2025);
    render(<FederalStateTaxCard estimate={estimate2025} />);
    expect(screen.getByText('YTD taxes paid')).toBeInTheDocument();
    expect(screen.getByText('Estimated refund')).toBeInTheDocument();
    expect(screen.getByText('$3,600')).toBeInTheDocument();
    expect(screen.getByText('18.93%')).toBeInTheDocument();

    const estimate2026 = buildTaxEstimate(2026);
    render(<FederalStateTaxCard estimate={estimate2026} />);
    expect(screen.getByText('Projected taxes paid')).toBeInTheDocument();
  });

  it('scorePassphrase rejects repeated single-character passphrases', () => {
    const repeated = scorePassphrase('aaaaaaaaaaaa');
    expect(repeated.label).toContain('Weak');
    expect(repeated.pct).toBeLessThan(50);

    const strong = scorePassphrase('Correct-Horse-99!');
    expect(strong.label).toContain('Strong');
    expect(strong.pct).toBe(100);
  });

  it('Demo Mode endpoints satisfy v3.19.0 cross-surface invariants', async () => {
    const network = (await handleDemoApiRequest(
      '/api/v1/cashflow/ledger-network?scope=household&month=2026-12',
    )) as {
      nodes: unknown[];
      edges: unknown[];
      reconciliation: { is_balanced: boolean };
    };
    expect(network.nodes.length).toBeGreaterThan(0);
    expect(network.edges.length).toBeGreaterThan(0);
    expect(network.reconciliation.is_balanced).toBe(true);

    const growth = (await handleDemoApiRequest(
      '/api/v1/portfolio/growth-inflows?scope=household',
    )) as {
      total_beginning_value_minor: number;
      total_net_contributions_minor: number;
      total_organic_growth_minor: number;
      total_ending_value_minor: number;
    };
    expect(
      growth.total_beginning_value_minor +
        growth.total_net_contributions_minor +
        growth.total_organic_growth_minor,
    ).toBe(growth.total_ending_value_minor);

    const analytics = (await handleDemoApiRequest(
      '/api/v1/portfolio/analytics?scope=household',
    )) as {
      tlh_opportunities: { symbol: string }[];
    };
    expect(analytics.tlh_opportunities.map((t) => t.symbol)).toEqual(['VXUS']);

    const mc = (await handleDemoApiRequest(
      '/api/v1/projections/monte-carlo?scope=household&years=20',
    )) as {
      basis: string;
      p90_spread_minor: number;
      p90_strategies: { id: string }[];
      reinvest_dividends: boolean;
    };
    expect(mc.basis).toBe('real');
    expect(mc.p90_spread_minor).toBeGreaterThan(0);
    expect(mc.p90_strategies.length).toBe(4);
    expect(mc.reinvest_dividends).toBe(true);

    const audit = (await handleDemoApiRequest(
      '/api/v1/system/finance-audit?scope=household',
    )) as {
      checks: unknown[];
    };
    expect(audit.checks.length).toBe(26);

    const dep = (await handleDemoApiRequest('/api/v1/system/deployment-status')) as {
      version: string;
    };
    expect(dep.version).toBe('3.23.6');

    const perf = (await handleDemoApiRequest(
      '/api/v1/portfolio/performance?scope=household',
    )) as {
      top_losers: { symbol: string; unrealized_gain_minor: number }[];
    };
    expect(perf.top_losers.map((l) => l.symbol)).toContain('VXUS');

    const taxEst = (await handleDemoApiRequest('/api/v1/tax/estimate?tax_year=2026')) as {
      safe_harbor_gap_minor: number;
      safe_harbor_target_minor: number;
    };
    expect(taxEst.safe_harbor_target_minor).toBe(12_529_000);
    expect(taxEst.safe_harbor_gap_minor).toBe(285_000);

    const mcOff = (await handleDemoApiRequest(
      '/api/v1/projections/monte-carlo?scope=household&years=25&reinvest_dividends=false',
    )) as {
      probability_of_success_bps: number;
      reinvest_dividends: boolean;
    };
    const mcOn = (await handleDemoApiRequest(
      '/api/v1/projections/monte-carlo?scope=household&years=25&reinvest_dividends=true',
    )) as {
      probability_of_success_bps: number;
    };
    expect(mcOff.reinvest_dividends).toBe(false);
    expect(mcOff.probability_of_success_bps).toBeLessThan(mcOn.probability_of_success_bps);

    const assumptions = (await handleDemoApiRequest('/api/v1/projections/assumptions')) as {
      account_assumptions: unknown[];
    };
    expect(assumptions.account_assumptions.length).toBe(4);
  });

  it('streamAdvisorMessage falls back to POST /messages when SSE stream drops before any delta', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'tok' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/messages/stream')) {
        const emptyStream = new ReadableStream({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(': keepalive\n\n'));
            controller.close();
          },
        });
        return new Response(emptyStream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      if (url.endsWith('/messages')) {
        return new Response(
          JSON.stringify({
            thread: {
              id: 't-1',
              scope: 'household',
              title: 'Test Thread',
              context_preset: 'all',
              created_at: '2026-12-22T00:00:00Z',
              updated_at: '2026-12-22T00:00:00Z',
              message_count: 2,
            },
            user_message: {
              id: 'm-1',
              thread_id: 't-1',
              role: 'user',
              content: 'Hello',
              context_tags: [],
              citations: [],
              key_metrics: [],
              suggested_actions: [],
              follow_ups: [],
              grounding_steps: [],
              created_at: '2026-12-22T00:00:00Z',
            },
            assistant_message: {
              id: 'm-2',
              thread_id: 't-1',
              role: 'assistant',
              content: 'Fallback response',
              context_tags: [],
              citations: [],
              key_metrics: [],
              suggested_actions: [],
              follow_ups: [],
              grounding_steps: [],
              created_at: '2026-12-22T00:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const onDone = vi.fn();
    const onError = vi.fn();
    try {
      await streamAdvisorMessage(
        't-1',
        { content: 'Hello', scope: 'household', context_preset: 'all' },
        { onDone, onError },
      );
      expect(onDone).toHaveBeenCalledTimes(1);
      expect(onError).not.toHaveBeenCalled();
    } finally {
      fetchSpy.mockRestore();
    }
  });
});
