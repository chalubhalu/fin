import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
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
      expect(screen.queryByTestId('mc-success-prob')).toBeNull();
      expect(mcCard).not.toHaveTextContent('Success Probability');
      expect(screen.getByTestId('mc-p90-spread')).toHaveTextContent('Upside (P50 → P90): +$3,500,000');
      expect(screen.getByTestId('mc-p90-strategies')).toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: /Explore with Advisor/i }).length).toBeGreaterThanOrEqual(2);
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

  it('prunes Nominal/Table toggles, auto-aligns to effective_unified_return_bps, and supports DRIP toggle in Assumptions', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
      if (url.includes('/api/v1/projections/assumptions')) {
        return new Response(
          JSON.stringify({
            use_cashflow_savings: true,
            cashflow_scenario: 'typical',
            use_unified_return: true,
            unified_return_bps: 700,
            effective_unified_return_bps: 1120,
            using_10y_mix_default: true,
            inflation_bps: 250,
            horizon_years: 20,
            account_assumptions: [],
            historical_10y_model: {
              basis: '10y_weighted_asset_mix',
              period_label: '2016–2025',
              source_citation: 'Trailing 10Y ETF proxies',
              weighted_return_10y_bps: 1120,
              weighted_price_return_bps: 970,
              weighted_dividend_yield_bps: 150,
              historical_cagr_bps: 1080,
              total_assets_minor: 150_000_000,
              buckets: [],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            base_year: 2026,
            horizon_years: 20,
            inflation_bps: 250,
            starting_net_worth_minor: 150_000_000,
            ending_nominal_net_worth_minor: 900_000_000,
            ending_real_net_worth_minor: 550_000_000,
            effective_unified_return_bps: 1120,
            using_10y_mix_default: true,
            reinvest_dividends: true,
            projected_reinvested_dividends_minor: 120_000_000,
            annual_dividend_income_minor: 2_250_000,
            points: [
              {
                year: 2026,
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
              },
              {
                year: 2046,
                nominal_net_worth_minor: 900_000_000,
                real_net_worth_minor: 550_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
              },
            ],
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
            simulations: 1000,
            years: 20,
            starting_net_worth_minor: 150_000_000,
            final_p10_minor: 320_000_000,
            final_p50_minor: 540_000_000,
            final_p90_minor: 890_000_000,
            probability_of_success_bps: 9140,
            bands: [],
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

      await waitFor(() => {
        expect(screen.getByTestId('forecast-ending-real')).toHaveTextContent('$5,500,000');
      });
      expect(screen.queryByRole('button', { name: 'Nominal' })).toBeNull();
      expect(screen.queryByRole('button', { name: 'Table' })).toBeNull();

      const toggle = screen.getByTestId('forecast-assumptions-toggle');
      expect(toggle).toHaveAttribute('aria-expanded', 'false');
      expect(toggle).toHaveTextContent('10Y Mix: 11.2%');
      expect(toggle).toHaveTextContent('DRIP: ON (+$1.2M)');

      fireEvent.click(toggle);
      expect(screen.getByTestId('growth-rate-slider')).toHaveValue('11.2');
      const dripBtn = screen.getByTestId('forecast-drip-toggle');
      expect(dripBtn).toHaveAttribute('aria-pressed', 'true');
      fireEvent.click(dripBtn);
      expect(dripBtn).toHaveAttribute('aria-pressed', 'false');
    } finally {
      qc.clear();
    }
  });

  it('v3.15.3: hides inline milestone form by default, opens AddMilestoneModal with presets & More options, and posts payload', async () => {
    const milestonePosts: Array<{ url: string; body: unknown }> = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/projections/milestones')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        milestonePosts.push({ url, body });
        return new Response(
          JSON.stringify({
            id: 'ms-1',
            ...body,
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
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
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
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
              },
              {
                year: 2046,
                nominal_net_worth_minor: 520_000_000,
                real_net_worth_minor: 360_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
              },
            ],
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
            simulations: 500,
            years: 20,
            starting_net_worth_minor: 150_000_000,
            final_p10_minor: 320_000_000,
            final_p50_minor: 540_000_000,
            final_p90_minor: 890_000_000,
            probability_of_success_bps: 9140,
            bands: [],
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

      // Zero milestone form inputs render on Plan by default
      expect(screen.queryByTestId('add-milestone-modal')).toBeNull();
      expect(screen.queryByPlaceholderText('e.g. Early Retirement')).toBeNull();
      expect(screen.queryByTestId('add-milestone-btn')).toBeNull();

      // Empty state quick preset chip opens modal pre-populated with Home Purchase
      const quickHome = await screen.findByTestId('empty-milestone-preset-home');
      fireEvent.click(quickHome);

      const modal = await screen.findByTestId('add-milestone-modal');
      expect(modal).toBeInTheDocument();
      expect(screen.getByLabelText('Title')).toHaveValue('Home Purchase');
      expect(screen.getByLabelText('Target Year')).toHaveValue(2031);

      // More options are collapsed by default
      expect(screen.queryByLabelText('Person (optional)')).toBeNull();
      expect(screen.queryByLabelText('One-Time Impact')).toBeNull();

      // Close via Escape and reopen via header + Add button
      fireEvent.keyDown(document, { key: 'Escape' });
      expect(screen.queryByTestId('add-milestone-modal')).toBeNull();

      fireEvent.click(screen.getByTestId('open-add-milestone-btn'));
      expect(await screen.findByTestId('add-milestone-modal')).toBeInTheDocument();

      // Tap Home Purchase preset chip inside modal, enter target amount, expand More options
      fireEvent.click(screen.getByTestId('milestone-preset-home'));
      expect(screen.queryByTestId('milestone-smart-callout')).toBeNull();
      expect(screen.getByLabelText('Title')).toHaveValue('Home Purchase');
      expect(screen.getByLabelText('Target Year')).toHaveValue(2031);

      // Selecting Retirement or Sabbatical shows the smart W-2 callout
      fireEvent.click(screen.getByTestId('milestone-preset-retirement'));
      expect(screen.getByTestId('milestone-smart-callout')).toHaveTextContent(
        'Automatically turns off W-2 income & contributions after 2041',
      );
      fireEvent.click(screen.getByTestId('milestone-preset-sabbatical'));
      expect(screen.getByTestId('milestone-smart-callout')).toHaveTextContent(
        'Automatically pauses W-2 savings contributions during 2029',
      );

      // Switch back to Home Purchase for submission check
      fireEvent.click(screen.getByTestId('milestone-preset-home'));
      expect(screen.queryByTestId('milestone-smart-callout')).toBeNull();

      fireEvent.change(screen.getByLabelText('Target Net Worth / Goal Amount'), {
        target: { value: '300000' },
      });

      fireEvent.click(screen.getByTestId('milestone-more-options-toggle'));
      fireEvent.change(screen.getByLabelText('Person (optional)'), {
        target: { value: 'Jordan' },
      });
      fireEvent.change(screen.getByLabelText('One-Time Impact'), {
        target: { value: '-150000' },
      });

      fireEvent.click(screen.getByTestId('add-milestone-btn'));

      await waitFor(() => {
        expect(milestonePosts).toHaveLength(1);
        expect(milestonePosts[0]?.body).toEqual({
          title: 'Home Purchase',
          target_year: 2031,
          category: 'home',
          target_amount_minor: 30_000_000,
          impact_minor: -15_000_000,
          linked_person_name: 'Jordan',
        });
      });

      await waitFor(() => {
        expect(screen.queryByTestId('add-milestone-modal')).toBeNull();
      });
    } finally {
      qc.clear();
    }
  });

  it('v3.15.3: renders modeling_effect badge on milestone cards and accepts milestone W-2 fields in ForecastResponseSchema', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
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
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            base_year: 2026,
            horizon_years: 20,
            inflation_bps: 250,
            starting_net_worth_minor: 150_000_000,
            ending_nominal_net_worth_minor: 410_000_000,
            ending_real_net_worth_minor: 290_000_000,
            points: [
              {
                year: 2026,
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
                w2_income_active: true,
                w2_income_factor_bps: 10000,
                annual_contribution_minor: 6_000_000,
              },
              {
                year: 2042,
                nominal_net_worth_minor: 410_000_000,
                real_net_worth_minor: 290_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
                w2_income_active: false,
                w2_income_factor_bps: 0,
                annual_contribution_minor: -8_000_000,
              },
            ],
            milestones_summary: [
              {
                id: 'ms-retire-1',
                title: 'Retirement',
                category: 'retirement',
                target_year: 2041,
                target_amount_minor: 300_000_000,
                impact_minor: 0,
                linked_person_name: null,
                progress_bps: 5000,
                years_remaining: 15,
                projected_hit_year: 2040,
                years_ahead_or_behind: 1,
                extra_monthly_needed_minor: 0,
                funded: true,
                gap_minor: 0,
                modeling_effect: 'W-2 income & contributions stop after 2041',
              },
            ],
            milestone_effects: [
              {
                milestone_id: 'ms-retire-1',
                title: 'Retirement',
                category: 'retirement',
                target_year: 2041,
                effect: 'W-2 income & contributions stop after 2041',
                linked_person_name: null,
              },
            ],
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
            simulations: 500,
            years: 20,
            starting_net_worth_minor: 150_000_000,
            final_p10_minor: 200_000_000,
            final_p50_minor: 290_000_000,
            final_p90_minor: 420_000_000,
            probability_of_success_bps: 8500,
            bands: [],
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

      const effectPill = await screen.findByTestId('milestone-effect-ms-retire-1');
      expect(effectPill).toHaveTextContent('W-2 income & contributions stop after 2041');
    } finally {
      qc.clear();
    }
  });

  it('v3.16.3: Low/Typical/High scenario toggles adjust growth rate & simulate, and DRIP off shows effective compounding rate', async () => {
    const simulatePayloads: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/projections/simulate')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        simulatePayloads.push(body);
        return new Response(
          JSON.stringify({
            scope: 'household',
            base_year: 2026,
            horizon_years: 20,
            inflation_bps: 250,
            starting_net_worth_minor: 150_000_000,
            ending_nominal_net_worth_minor: 520_000_000,
            ending_real_net_worth_minor: 360_000_000,
            effective_unified_return_bps: Number(body['unified_return_bps'] ?? 1120),
            reinvest_dividends: Boolean(body['reinvest_dividends'] ?? true),
            points: [
              {
                year: 2026,
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                partner_ages: [],
                dependent_ages: [],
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
            unified_return_bps: 1120,
            effective_unified_return_bps: 1120,
            using_10y_mix_default: true,
            inflation_bps: 250,
            horizon_years: 20,
            account_assumptions: [],
            historical_10y_model: {
              basis: '10y_weighted_asset_mix',
              period_label: '2016–2025',
              source_citation: 'Trailing 10Y ETF proxies',
              weighted_return_10y_bps: 1120,
              weighted_price_return_bps: 970,
              weighted_dividend_yield_bps: 150,
              historical_cagr_bps: 1080,
              total_assets_minor: 150_000_000,
              buckets: [],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/projections/forecast')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            base_year: 2026,
            horizon_years: 20,
            inflation_bps: 250,
            starting_net_worth_minor: 150_000_000,
            ending_nominal_net_worth_minor: 520_000_000,
            ending_real_net_worth_minor: 360_000_000,
            effective_unified_return_bps: 1120,
            using_10y_mix_default: true,
            reinvest_dividends: true,
            points: [
              {
                year: 2026,
                nominal_net_worth_minor: 150_000_000,
                real_net_worth_minor: 150_000_000,
                partner_ages: [],
                dependent_ages: [],
                milestones_hit: [],
              },
            ],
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
            simulations: 500,
            years: 20,
            starting_net_worth_minor: 150_000_000,
            final_p10_minor: 320_000_000,
            final_p50_minor: 540_000_000,
            final_p90_minor: 890_000_000,
            probability_of_success_bps: 9140,
            bands: [],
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

      const toggle = await screen.findByTestId('forecast-assumptions-toggle');
      fireEvent.click(toggle);

      const rateVal = await screen.findByTestId('effective-growth-rate-value');
      expect(rateVal).toHaveTextContent('11.20%');

      // Clicking Low lowers effective growth rate by 2.0% (11.20 -> 9.20)
      fireEvent.click(screen.getByRole('radio', { name: 'Low' }));
      expect(rateVal).toHaveTextContent('9.20%');
      await waitFor(() => {
        expect(
          simulatePayloads.some(
            (p) => p['cashflow_scenario'] === 'low' && p['unified_return_bps'] === 920,
          ),
        ).toBe(true);
      });

      // Clicking High raises effective growth rate by 1.5% above baseRet (11.20 -> 12.70)
      fireEvent.click(screen.getByRole('radio', { name: 'High' }));
      expect(rateVal).toHaveTextContent('12.70%');
      await waitFor(() => {
        expect(
          simulatePayloads.some(
            (p) => p['cashflow_scenario'] === 'high' && p['unified_return_bps'] === 1270,
          ),
        ).toBe(true);
      });

      // Toggling DRIP Off immediately reduces effective growth rate by 1.50% (12.70 -> 11.20)
      fireEvent.click(screen.getByTestId('forecast-drip-toggle'));
      expect(rateVal).toHaveTextContent('11.20%');
      expect(screen.getByText(/excl\. 1\.50% div · DRIP off/)).toBeInTheDocument();
      await waitFor(() => {
        expect(simulatePayloads.some((p) => p['reinvest_dividends'] === false)).toBe(true);
      });
    } finally {
      qc.clear();
    }
  });
});
