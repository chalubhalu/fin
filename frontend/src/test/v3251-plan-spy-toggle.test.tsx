import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ForecastPage } from '../features/forecast/ForecastPage';
import { buildForecastResponse } from '../lib/demo/state';

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe('v3.25.1 Plan Current Portfolio vs SPY Toggle', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });

  it('switches between Current Portfolio and SPY, updating subtitle and passing benchmark_mode=spy', async () => {
    const baseForecast = buildForecastResponse('household');
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), { status: 200 });
      }
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(JSON.stringify(baseForecast), { status: 200 });
      }
      if (url.includes('/api/v1/projections/assumptions')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            use_cashflow_savings: true,
            cashflow_scenario: 'typical',
            use_unified_return: true,
            unified_return_bps: 700,
            inflation_bps: 280,
            horizon_years: 25,
            account_assumptions: [],
            historical_10y_model: baseForecast.historical_10y_model,
          }),
          { status: 200 },
        );
      }
      if (url.includes('/api/v1/projections/simulate')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as {
          benchmark_mode?: 'portfolio' | 'spy';
          unified_return_bps?: number;
        };
        return new Response(
          JSON.stringify(
            buildForecastResponse('household', {
              benchmark_mode: body.benchmark_mode,
              unified_return_bps: body.unified_return_bps,
            }),
          ),
          { status: 200 },
        );
      }
      if (url.includes('/api/v1/projections/monte-carlo')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            years: 25,
            simulations: 500,
            starting_net_worth_minor: baseForecast.starting_net_worth_minor,
            final_p10_minor: 500_000_000,
            final_p50_minor: 900_000_000,
            final_p90_minor: 1_400_000_000,
            bands: [],
            benchmark_mode: url.includes('benchmark_mode=spy') ? 'spy' : 'portfolio',
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    vi.stubGlobal('fetch', fetchMock);
    renderWithQuery(<ForecastPage onNavigate={vi.fn()} />);

    const spyBtn = await screen.findByTestId('plan-mode-spy');
    const portfolioBtn = screen.getByTestId('plan-mode-portfolio');
    expect(portfolioBtn.getAttribute('aria-pressed')).toBe('true');
    expect(await screen.findByText(/12\.1% 10Y mix/)).toBeTruthy();

    fireEvent.click(spyBtn);

    expect(spyBtn.getAttribute('aria-pressed')).toBe('true');
    expect(await screen.findByText(/SPY 10Y \(13\.3%\)/)).toBeTruthy();

    await waitFor(() => {
      const hasSpyMc = fetchMock.mock.calls.some(([u]) =>
        String(u).includes('/api/v1/projections/monte-carlo') && String(u).includes('benchmark_mode=spy'),
      );
      const hasSpySim = fetchMock.mock.calls.some(
        ([u, req]) =>
          String(u).includes('/api/v1/projections/simulate') &&
          String((req as RequestInit | undefined)?.body ?? '').includes('"benchmark_mode":"spy"'),
      );
      expect(hasSpyMc).toBe(true);
      expect(hasSpySim).toBe(true);
    });

    fireEvent.click(portfolioBtn);
    expect(portfolioBtn.getAttribute('aria-pressed')).toBe('true');
    expect(await screen.findByText(/12\.1% 10Y mix/)).toBeTruthy();
  });
});
