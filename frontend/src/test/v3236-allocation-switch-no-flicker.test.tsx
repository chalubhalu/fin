import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { OverviewPage } from '../features/overview/OverviewPage';
import { useUiStore } from '../stores/ui-store';

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

describe('v3.23.6 Allocation Asset Type -> Holdings gauge switch without flicker', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ scope: 'household', privacyMode: false });
  });

  function installFetchMock(holdingsPromise: Promise<Response>) {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/portfolio/holdings')) {
        return holdingsPromise;
      }
      if (url.includes('/api/v1/portfolio/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 10_000_000,
            total_cost_basis_minor: 8_000_000,
            unrealized_gain_minor: 2_000_000,
            unrealized_gain_bps: 2500,
            by_asset_class: [],
            by_account_class: [],
            allocation_by_asset_type: [
              {
                key: 'equity',
                label: 'US Equities',
                value_minor: 7_500_000,
                pct_bps: 7500,
                color: '#3b82f6',
              },
              {
                key: 'cash',
                label: 'Cash & MMF',
                value_minor: 2_500_000,
                pct_bps: 2500,
                color: '#10b981',
              },
            ],
            account_count: 2,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            net_worth_minor: 10_000_000,
            assets_minor: 10_000_000,
            liabilities_minor: 0,
            account_count: 2,
            stale_count: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/history')) {
        return new Response(JSON.stringify({ scope: 'household', points: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            period_label: 'This month',
            income_minor: 1_000_000,
            expense_minor: 400_000,
            net_minor: 600_000,
            savings_rate_bps: 6000,
            top_categories: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/estimate')) {
        return new Response(
          JSON.stringify({ status: 'needs_setup', missing: ['tax_profile'] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/overview/layout')) {
        return new Response(
          JSON.stringify({ widgets: [{ id: 'portfolio_summary', visible: true, order: 0 }] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });
  }

  it('keeps gauge mounted with aria-busy="true" while holdings fetch is pending, then transitions to Holdings without flashing empty state', async () => {
    const deferredHoldings = createDeferred<Response>();
    installFetchMock(deferredHoldings.promise);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={() => {}} />
        </QueryClientProvider>,
      );

      const gauge = await screen.findByTestId('gauge-asset-type');
      await screen.findByText('US Equities');
      expect(gauge).toHaveTextContent('Allocation by Asset type');
      expect(gauge).toHaveTextContent('US Equities');

      // Click Holdings while /api/v1/portfolio/holdings is still pending
      fireEvent.click(screen.getByRole('button', { name: 'Holdings' }));

      // Active pill updates immediately, empty state NEVER flashes, and SVG stays mounted with aria-busy="true"
      expect(gauge).toHaveTextContent('Allocation by Holdings');
      expect(gauge).not.toHaveTextContent('No allocation data yet.');
      expect(gauge.querySelector('[aria-busy="true"]')).not.toBeNull();
      expect(gauge.querySelector('svg')).not.toBeNull();

      // Resolve holdings
      deferredHoldings.resolve(
        new Response(
          JSON.stringify({
            scope: 'household',
            holdings: [
              {
                id: 'h-vti',
                account_id: 'acc-1',
                account_name: 'Brokerage',
                symbol: 'VTI',
                name: 'Vanguard Total Stock Market ETF',
                asset_class: 'equity',
                quantity_decimal: '200',
                unit_price_decimal: '300.00',
                market_value_minor: 6_000_000,
                cost_basis_minor: 4_800_000,
                cost_basis_method: 'fifo',
                unrealized_gain_minor: 1_200_000,
                unrealized_gain_bps: 2500,
                as_of: '2026-12-22',
              },
              {
                id: 'h-vxus',
                account_id: 'acc-1',
                account_name: 'Brokerage',
                symbol: 'VXUS',
                name: 'Vanguard Total International Stock ETF',
                asset_class: 'equity',
                quantity_decimal: '100',
                unit_price_decimal: '400.00',
                market_value_minor: 4_000_000,
                cost_basis_minor: 3_200_000,
                cost_basis_method: 'fifo',
                unrealized_gain_minor: 800_000,
                unrealized_gain_bps: 2500,
                as_of: '2026-12-22',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      );

      await waitFor(() => {
        expect(gauge).toHaveTextContent('VTI');
      });
      expect(gauge).toHaveTextContent('VXUS');
      expect(gauge.querySelector('[aria-busy="true"]')).toBeNull();
    } finally {
      qc.clear();
    }
  });

  it('shows genuine empty state when holdings resolves to []', async () => {
    const deferredHoldings = createDeferred<Response>();
    installFetchMock(deferredHoldings.promise);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={() => {}} />
        </QueryClientProvider>,
      );

      const gauge = await screen.findByTestId('gauge-asset-type');
      await screen.findByText('US Equities');
      fireEvent.click(screen.getByRole('button', { name: 'Holdings' }));

      deferredHoldings.resolve(
        new Response(JSON.stringify({ scope: 'household', holdings: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      );

      await waitFor(() => {
        expect(gauge).toHaveTextContent('No allocation data yet.');
      });
    } finally {
      qc.clear();
    }
  });
});
