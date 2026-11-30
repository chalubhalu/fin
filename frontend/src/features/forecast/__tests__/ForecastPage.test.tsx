import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ForecastPage } from '../ForecastPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.31.0 ForecastPage Monte Carlo Simulation Card', () => {
  let origRO: typeof globalThis.ResizeObserver;

  beforeEach(() => {
    origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });

  afterEach(() => {
    globalThis.ResizeObserver = origRO;
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false, scope: 'household' });
  });

  it('renders Monte Carlo P10/P50/P90 probabilistic simulation and respects privacyMode', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
            status: 'ok',
            scope: 'household',
            base_year: 2026,
            horizon_years: 20,
            inflation_bps: 250,
            starting_net_worth_minor: 150_000_000,
            ending_nominal_net_worth_minor: 520_000_000,
            ending_real_net_worth_minor: 360_000_000,
            points: [
              {
                year: 2026,
                partner_ages: [{ name: 'Alex Chen', age: 36 }],
                dependent_ages: [],
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                milestones_hit: [],
              },
              {
                year: 2046,
                partner_ages: [{ name: 'Alex Chen', age: 56 }],
                dependent_ages: [],
                nominal_net_worth_minor: 520_000_000,
                real_net_worth_minor: 360_000_000,
                milestones_hit: [],
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/assumptions')) {
        return new Response(
          JSON.stringify({
            use_cashflow_savings: true,
            cashflow_scenario: 'typical',
            use_unified_return: true,
            unified_return_bps: 700,
            inflation_bps: 250,
            horizon_years: 20,
            account_assumptions: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/milestones')) {
        return new Response(JSON.stringify({ milestones: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/projections/monte-carlo')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            years: 20,
            simulations: 500,
            starting_net_worth_minor: 150_000_000,
            target_net_worth_minor: 400_000_000,
            probability_of_success_bps: 9140,
            final_p10_minor: 320_000_000,
            final_p50_minor: 540_000_000,
            final_p90_minor: 890_000_000,
            bands: [
              {
                year: 2026,
                p10_minor: 150_000_000,
                p25_minor: 150_000_000,
                p50_minor: 150_000_000,
                p75_minor: 150_000_000,
                p90_minor: 150_000_000,
              },
              {
                year: 2046,
                p10_minor: 320_000_000,
                p25_minor: 420_000_000,
                p50_minor: 540_000_000,
                p75_minor: 710_000_000,
                p90_minor: 890_000_000,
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
          <ForecastPage />
        </QueryClientProvider>,
      );

      const mcCard = await screen.findByTestId('monte-carlo-card');
      expect(mcCard).toHaveTextContent('Monte Carlo Probabilistic Simulation (P10 / P50 / P90)');
      expect(screen.getByTestId('mc-success-prob')).toHaveTextContent('91.40% Success Probability');
      expect(screen.getByTestId('mc-final-p10')).toHaveTextContent('$3,200,000');
      expect(screen.getByTestId('mc-final-p50')).toHaveTextContent('$5,400,000');
      expect(screen.getByTestId('mc-final-p90')).toHaveTextContent('$8,900,000');

      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(screen.getByTestId('mc-final-p50')).not.toHaveTextContent('$5,400,000');
    } finally {
      qc.clear();
    }
  });
});
