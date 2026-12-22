import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PortfolioPage } from '../PortfolioPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.31.0 PortfolioPage Quantitative Analytics & Household TLH', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false, scope: 'household' });
  });

  it('renders TWRR, XIRR, SPY/VTI benchmarks, projected dividends, and TLH 30-day wash-sale guard respecting privacyMode', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/portfolio/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 50_000_000,
            total_cost_basis_minor: 40_000_000,
            unrealized_gain_minor: 10_000_000,
            unrealized_gain_bps: 2500,
            by_asset_class: [],
            by_account_class: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/holdings')) {
        return new Response(JSON.stringify({ holdings: [] }), {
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
      if (url.includes('/api/v1/portfolio/performance')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_market_value_minor: 50_000_000,
            total_cost_basis_minor: 40_000_000,
            unrealized_gain_minor: 10_000_000,
            unrealized_gain_bps: 2500,
            has_stale_quotes: false,
            by_asset_class: [],
            by_account_class: [],
            top_gainers: [],
            top_losers: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/growth-inflows')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_beginning_value_minor: 40_000_000,
            total_net_contributions_minor: 5_000_000,
            total_organic_growth_minor: 5_000_000,
            total_dividends_minor: 950_000,
            total_ending_value_minor: 50_000_000,
            weighted_growth_bps: 1250,
            statements: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/analytics')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            twrr_bps: 1485,
            xirr_bps: 1542,
            has_sufficient_history: true,
            spy_return_bps: 1410,
            vti_return_bps: 1395,
            projected_annual_dividend_minor: 1_965_000,
            portfolio_yield_bps: 155,
            tlh_opportunities: [
              {
                symbol: 'VXUS',
                account_id: 'acct-tax',
                account_name: 'Schwab Joint Brokerage',
                unrealized_loss_minor: 245_000,
                est_tax_savings_minor: 90_650,
                wash_sale_risk: false,
                wash_sale_reason: null,
              },
              {
                symbol: 'BND',
                account_id: 'acct-tax',
                account_name: 'Schwab Joint Brokerage',
                unrealized_loss_minor: 168_000,
                est_tax_savings_minor: 62_160,
                wash_sale_risk: true,
                wash_sale_reason: 'Bought in partner Vanguard 401(k) within 30 days',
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
          <PortfolioPage />
        </QueryClientProvider>,
      );

      const card = await screen.findByTestId('portfolio-quant-card');
      expect(screen.getByTestId('quant-twrr')).toHaveTextContent('+14.85%');
      expect(screen.getByTestId('quant-xirr')).toHaveTextContent('+15.42%');
      expect(screen.getByTestId('benchmark-spy-badge')).toHaveTextContent('SPY (30d): +14.10%');
      expect(screen.getByTestId('benchmark-vti-badge')).toHaveTextContent('VTI (30d): +13.95%');
      expect(screen.getByTestId('quant-projected-dividends')).toHaveTextContent('$19,650');
      expect(screen.getByTestId('quant-yield')).toHaveTextContent('1.55%');

      expect(screen.getByTestId('wash-sale-badge-VXUS')).toHaveTextContent('Clear (30d)');
      expect(screen.getByTestId('wash-sale-badge-BND')).toHaveTextContent('Wash-Sale Risk (30d)');
      expect(card).toHaveTextContent('Bought in partner Vanguard 401(k) within 30 days');

      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(screen.getByTestId('quant-projected-dividends')).not.toHaveTextContent('$19,650');
    } finally {
      qc.clear();
    }
  });
});
