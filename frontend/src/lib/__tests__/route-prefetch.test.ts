import { afterEach, describe, expect, it, vi } from 'vitest';
import { QueryClient } from '@tanstack/react-query';
import { prefetchRouteData } from '../route-prefetch';

describe('v2.26.4 route-prefetch prefetchRouteData', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('warms primary React Query keys for accounts, portfolio, transactions, cashflow, and checklist', async () => {
    const requestedUrls: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      requestedUrls.push(url);

      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/connections')) {
        return new Response(JSON.stringify({ connections: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            net_worth_minor: 10_000_000,
            assets_minor: 10_000_000,
            liabilities_minor: 0,
            day_change_minor: 0,
            day_change_bps: 0,
            live_priced_count: 0,
            untracked_accounts: [],
            crash_anomalies: [],
            accounts: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 0,
            cost_basis_minor: 0,
            unrealized_gain_minor: 0,
            unrealized_gain_bps: 0,
            allocations: [],
            holdings_count: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/holdings')) {
        return new Response(JSON.stringify({ scope: 'household', holdings: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/portfolio/performance')) {
        return new Response(
          JSON.stringify({ scope: 'household', total_value_minor: 0, accounts: [] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/growth-inflows')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 0,
            total_inflows_minor: 0,
            total_market_growth_minor: 0,
            points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(JSON.stringify({ scope: 'household', total: 0, transactions: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(JSON.stringify({ categories: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/checklist')) {
        return new Response(
          JSON.stringify({
            member_id: null,
            completed_count: 0,
            total_count: 0,
            pending_count: 0,
            completion_bps: 0,
            members: [],
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spy = vi.spyOn(qc, 'prefetchQuery');

    try {
      prefetchRouteData(qc, 'accounts', 'household');
      prefetchRouteData(qc, 'portfolio', 'household');
      prefetchRouteData(qc, 'transactions', 'household');
      prefetchRouteData(qc, 'cashflow', 'household');
      prefetchRouteData(qc, 'checklist', 'household');
      prefetchRouteData(qc, 'tax', 'household');
      prefetchRouteData(qc, 'forecast', 'household');
      prefetchRouteData(qc, 'credit', 'household');
      prefetchRouteData(qc, 'documents', 'household');
      prefetchRouteData(qc, 'advisor', 'household');
      prefetchRouteData(qc, 'household', 'household');

      const keys = spy.mock.calls.map((c) => JSON.stringify(c[0].queryKey));
      expect(keys).toContain(JSON.stringify(['accounts', 'household']));
      expect(keys).toContain(JSON.stringify(['connections']));
      expect(keys).toContain(JSON.stringify(['portfolio', 'summary', 'household']));
      expect(keys).toContain(JSON.stringify(['portfolio', 'holdings', 'household']));
      expect(keys).toContain(JSON.stringify(['transactions', 'household', '', '', '']));
      expect(keys).toContain(JSON.stringify(['categories']));
      expect(keys).toContain(JSON.stringify(['checklist', 'all']));
      expect(keys).toContain(JSON.stringify(['tax', 'profile', 2026]));
      expect(keys).toContain(JSON.stringify(['projections', 'forecast', 'household']));
      expect(keys).toContain(JSON.stringify(['credit', 'summary', 'household']));
      expect(keys).toContain(JSON.stringify(['documents', 'household', 'all', '']));
      expect(keys).toContain(JSON.stringify(['advisor', 'recommendations', 'household']));
      expect(keys).toContain(JSON.stringify(['household', 'summary']));

      await vi.waitFor(() => {
        expect(requestedUrls.some((u) => u.includes('/api/v1/portfolio/summary'))).toBe(true);
        expect(requestedUrls.some((u) => u.includes('/api/v1/checklist'))).toBe(true);
      });
    } finally {
      qc.clear();
    }
  });
});
