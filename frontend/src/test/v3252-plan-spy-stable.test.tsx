import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ForecastPage } from '../features/forecast/ForecastPage';
import { buildForecastResponse } from '../lib/demo/state';
import type { ForecastResponse } from '../types/api';

function makeDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function makeForecastWithEnding(
  base: ForecastResponse,
  endingRealMinor: number,
  mode: 'portfolio' | 'spy',
  returnBps: number,
): ForecastResponse {
  const lastIdx = base.points.length - 1;
  return {
    ...base,
    benchmark_mode: mode,
    effective_unified_return_bps: returnBps,
    ending_real_net_worth_minor: endingRealMinor,
    ending_nominal_net_worth_minor: endingRealMinor,
    points: base.points.map((pt, idx) =>
      idx === lastIdx
        ? {
            ...pt,
            real_net_worth_minor: endingRealMinor,
            nominal_net_worth_minor: endingRealMinor,
          }
        : pt,
    ),
  };
}

function renderWithClient(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return { client, ...render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>) };
}

describe('v3.25.2 Plan SPY vs Current Portfolio toggle stability', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });

  it('never flashes an intermediate optimistic value before server simulation resolves', async () => {
    const baseForecast = buildForecastResponse('household');
    const portfolioForecast = makeForecastWithEnding(baseForecast, 10_000_000_000, 'portfolio', 1210);
    const spyForecast = makeForecastWithEnding(baseForecast, 13_333_300_000, 'spy', 1330);
    const deferredSpy = makeDeferred<Response>();

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url.includes('/api/v1/auth/csrf')) {
          return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), { status: 200 });
        }
        if (url.includes('/api/v1/projections/forecast')) {
          return new Response(JSON.stringify(portfolioForecast), { status: 200 });
        }
        if (url.includes('/api/v1/projections/assumptions')) {
          return new Response(
            JSON.stringify({
              scope: 'household',
              use_cashflow_savings: true,
              cashflow_scenario: 'typical',
              use_unified_return: true,
              unified_return_bps: 700,
              effective_unified_return_bps: 1210,
              inflation_bps: 280,
              horizon_years: 25,
              account_assumptions: [],
              historical_10y_model: baseForecast.historical_10y_model,
            }),
            { status: 200 },
          );
        }
        if (url.includes('/api/v1/projections/simulate')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { benchmark_mode?: string };
          if (body.benchmark_mode === 'spy') {
            return deferredSpy.promise;
          }
          return new Response(JSON.stringify(portfolioForecast), { status: 200 });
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
      }),
    );

    renderWithClient(<ForecastPage onNavigate={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');
    });

    const spyBtn = screen.getByTestId('plan-mode-spy');
    fireEvent.click(spyBtn);

    // Must remain on the authoritative portfolio value while SPY simulation is in flight.
    expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');

    // Once server responds, transitions exactly once to the authoritative SPY value.
    await act(async () => {
      deferredSpy.resolve(new Response(JSON.stringify(spyForecast), { status: 200 }));
      await deferredSpy.promise;
    });

    await waitFor(() => {
      expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$133,333,000');
    });
  });

  it('ignores stale out-of-order simulate responses when toggling rapidly SPY -> Portfolio', async () => {
    const baseForecast = buildForecastResponse('household');
    const portfolioForecast = makeForecastWithEnding(baseForecast, 10_000_000_000, 'portfolio', 1210);
    const spyForecast = makeForecastWithEnding(baseForecast, 14_444_400_000, 'spy', 1330);
    const deferredSpy = makeDeferred<Response>();

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url.includes('/api/v1/auth/csrf')) {
          return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), { status: 200 });
        }
        if (url.includes('/api/v1/projections/forecast')) {
          return new Response(JSON.stringify(portfolioForecast), { status: 200 });
        }
        if (url.includes('/api/v1/projections/assumptions')) {
          return new Response(
            JSON.stringify({
              scope: 'household',
              use_cashflow_savings: true,
              cashflow_scenario: 'typical',
              use_unified_return: true,
              unified_return_bps: 700,
              effective_unified_return_bps: 1210,
              inflation_bps: 280,
              horizon_years: 25,
              account_assumptions: [],
              historical_10y_model: baseForecast.historical_10y_model,
            }),
            { status: 200 },
          );
        }
        if (url.includes('/api/v1/projections/simulate')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { benchmark_mode?: string };
          if (body.benchmark_mode === 'spy') {
            return deferredSpy.promise;
          }
          return new Response(JSON.stringify(portfolioForecast), { status: 200 });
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
      }),
    );

    renderWithClient(<ForecastPage onNavigate={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');
    });

    const spyBtn = screen.getByTestId('plan-mode-spy');
    const portfolioBtn = screen.getByTestId('plan-mode-portfolio');

    // Start slow SPY request, then immediately toggle back to Current Portfolio.
    fireEvent.click(spyBtn);
    fireEvent.click(portfolioBtn);

    expect(portfolioBtn.getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');

    // Slow SPY response resolves AFTER user is back on Portfolio. Must NOT overwrite displayed value.
    await act(async () => {
      deferredSpy.resolve(new Response(JSON.stringify(spyForecast), { status: 200 }));
      await deferredSpy.promise;
      await Promise.resolve();
    });

    expect(portfolioBtn.getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');
    expect(screen.getByTestId('forecast-ending-real').textContent).not.toContain('$144,444,000');
  });

  it('does not clobber SPY return rate when assumptionsQuery refetches in the background', async () => {
    const baseForecast = buildForecastResponse('household');
    const portfolioForecast = makeForecastWithEnding(baseForecast, 10_000_000_000, 'portfolio', 1210);
    const spyForecast = makeForecastWithEnding(baseForecast, 13_333_300_000, 'spy', 1330);
    const mcCalls: string[] = [];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url.includes('/api/v1/auth/csrf')) {
          return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), { status: 200 });
        }
        if (url.includes('/api/v1/projections/forecast')) {
          return new Response(JSON.stringify(portfolioForecast), { status: 200 });
        }
        if (url.includes('/api/v1/projections/assumptions')) {
          return new Response(
            JSON.stringify({
              scope: 'household',
              use_cashflow_savings: true,
              cashflow_scenario: 'typical',
              use_unified_return: true,
              unified_return_bps: 700,
              effective_unified_return_bps: 1210,
              inflation_bps: 280,
              horizon_years: 25,
              account_assumptions: [],
              historical_10y_model: baseForecast.historical_10y_model,
            }),
            { status: 200 },
          );
        }
        if (url.includes('/api/v1/projections/simulate')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { benchmark_mode?: string };
          return new Response(
            JSON.stringify(body.benchmark_mode === 'spy' ? spyForecast : portfolioForecast),
            { status: 200 },
          );
        }
        if (url.includes('/api/v1/projections/monte-carlo')) {
          mcCalls.push(url);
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
      }),
    );

    const { client } = renderWithClient(<ForecastPage onNavigate={vi.fn()} />);

    const spyBtn = await screen.findByTestId('plan-mode-spy');
    await waitFor(() => {
      expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$100,000,000');
    });

    fireEvent.click(spyBtn);

    await waitFor(() => {
      expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$133,333,000');
      expect(mcCalls.some((u) => u.includes('benchmark_mode=spy') && u.includes('return_bps=1330'))).toBe(true);
    });

    const mcCallsBeforeRefetch = mcCalls.length;

    // Trigger a background assumptions refetch returning identical portfolio assumptions.
    await act(async () => {
      await client.invalidateQueries({ queryKey: ['projections', 'assumptions'] });
      await new Promise((r) => setTimeout(r, 20));
    });

    // Must remain in SPY mode at 13.3%, without requesting monte-carlo with portfolio return_bps=1210.
    expect(spyBtn.getAttribute('aria-pressed')).toBe('true');
    expect(await screen.findByText(/SPY 10Y \(13\.3%\)/)).toBeTruthy();
    expect(screen.getByTestId('forecast-ending-real').textContent).toContain('$133,333,000');
    const newMcCalls = mcCalls.slice(mcCallsBeforeRefetch);
    expect(newMcCalls.some((u) => u.includes('return_bps=1210'))).toBe(false);
  });
});
