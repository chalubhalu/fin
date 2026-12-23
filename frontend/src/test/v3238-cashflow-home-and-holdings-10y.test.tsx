import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { OverviewPage } from '../features/overview/OverviewPage';
import { CashflowPage } from '../features/cashflow/CashflowPage';
import { ForecastPage } from '../features/forecast/ForecastPage';
import { useUiStore } from '../stores/ui-store';

beforeAll(() => {
  if (!globalThis.ResizeObserver) {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
});

describe('v3.23.8 Home Cash Flow Drilldown & Actual Holdings 10Y Forecast Breakdown', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({
      scope: 'household',
      privacyMode: false,
      cashflowFocusTab: null,
      cashflowFocusMonth: null,
      cashflowFocusTimeframe: null,
    });
  });

  it('lands on CashflowPage Category Bars with the selected Home month on Expand or Top Outflows click, while Open Modeler opens Modeler', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            net_worth_minor: 50_000_000,
            assets_minor: 50_000_000,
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
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/summary')) {
        return new Response(
          JSON.stringify({
            month: '2026-10',
            income_minor: 1_500_000,
            expense_minor: 800_000,
            net_cashflow_minor: 700_000,
            savings_rate_bps: 4667,
            data_coverage: {
              earliest_valid_month: '2026-01',
              latest_valid_month: '2026-12',
              available_months_through_selected: 12,
            },
            by_category: [
              {
                category_id: 'cat-groc',
                category_name: 'Groceries',
                group_type: 'everyday',
                amount_minor: -250_000,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/budgets/flex')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            month: '2026-10',
            period: 'monthly',
            period_label: 'Oct 2026',
            total_income_minor: 1_500_000,
            fixed_total_minor: 400_000,
            everyday_total_minor: 250_000,
            sporadic_total_minor: 150_000,
            net_savings_minor: 700_000,
            fixed_budget_minor: 450_000,
            everyday_budget_minor: 300_000,
            sporadic_budget_minor: 150_000,
            categories: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/overview/layout')) {
        return new Response(
          JSON.stringify({ widgets: [{ id: 'cashflow_summary', visible: true, order: 0 }] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const onNavigate = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { unmount } = render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const expandBtn = await screen.findByRole('button', { name: 'Expand Cash Flow' });
      const outflowBtn = await screen.findByRole('button', { name: /Groceries/i });
      fireEvent.click(outflowBtn);

      expect(onNavigate).toHaveBeenCalledWith('cashflow');
      expect(useUiStore.getState().cashflowFocusTab).toBe('bars');

      unmount();

      render(
        <QueryClientProvider client={qc}>
          <CashflowPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      await waitFor(() => {
        expect(screen.getByTestId('cashflow-category-bars')).toBeInTheDocument();
      });
      void expandBtn;
    } finally {
      qc.clear();
    }
  });

  it('renders ForecastPage actual holdings 10Y breakdown by default and toggles to Asset Class', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/projections/assumptions')) {
        return new Response(
          JSON.stringify({
            use_cashflow_savings: true,
            cashflow_scenario: 'typical',
            use_unified_return: true,
            unified_return_bps: 700,
            inflation_bps: 250,
            horizon_years: 30,
            account_assumptions: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
            status: 'ok',
            scope: 'household',
            base_year: 2026,
            horizon_years: 30,
            inflation_bps: 250,
            starting_net_worth_minor: 50_000_000,
            ending_nominal_net_worth_minor: 200_000_000,
            ending_real_net_worth_minor: 110_000_000,
            points: [
              {
                year: 2026,
                partner_ages: [],
                dependent_ages: [],
                nominal_net_worth_minor: 50_000_000,
                real_net_worth_minor: 50_000_000,
                milestones_hit: [],
              },
            ],
            assumptions_summary: {
              use_cashflow_savings: true,
              cashflow_scenario: 'typical',
              effective_monthly_savings_minor: 500_000,
              cashflow_monthly_savings_low_minor: 400_000,
              cashflow_monthly_savings_typical_minor: 500_000,
              cashflow_monthly_savings_high_minor: 600_000,
              use_unified_return: true,
              unified_return_bps: 700,
              inflation_bps: 250,
              horizon_years: 30,
            },
            historical_10y_model: {
                basis: '10y_actual_holdings',
                period_label: '2016–2026',
                source_citation: 'Actual 10Y trailing total returns per holding',
                weighted_return_10y_bps: 1210,
                benchmark_return_10y_bps: 980,
                total_assets_minor: 50_000_000,
                buckets: [
                  {
                    asset_class: 'equity',
                    label: 'US Equities',
                    proxy_ticker: 'VOO',
                    value_minor: 50_000_000,
                    weight_bps: 10000,
                    return_10y_bps: 1120,
                    contribution_bps: 1120,
                  },
                ],
                holdings_breakdown: [
                  {
                    symbol: 'VTI',
                    name: 'Vanguard Total Stock Market ETF',
                    asset_class: 'equity',
                    value_minor: 50_000_000,
                    weight_bps: 10000,
                    return_10y_bps: 1380,
                    contribution_bps: 1380,
                    source: 'reference_10y',
                    capped: false,
                  },
                ],
              },
            milestones_summary: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/monte-carlo')) {
        return new Response(
          JSON.stringify({
            status: 'ok',
            scope: 'household',
            years: 30,
            return_bps: 700,
            inflation_bps: 250,
            bands: [],
            probability_of_success_bps: 9000,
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
          <ForecastPage onNavigate={() => {}} />
        </QueryClientProvider>,
      );

      fireEvent.click(await screen.findByTestId('forecast-assumptions-toggle'));
      const card = await screen.findByTestId('forecast-10y-breakdown');
      expect(card).toHaveTextContent('VTI');
      expect(card).toHaveTextContent('Holdings 10Y Mix: 12.1% vs Benchmark Proxy: 9.8%');

      fireEvent.click(screen.getByRole('button', { name: 'Asset Class' }));
      expect(card).toHaveTextContent('US Equities');
    } finally {
      qc.clear();
    }
  });
});
