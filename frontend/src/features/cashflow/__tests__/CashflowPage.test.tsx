import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CashflowPage } from '../CashflowPage';
import { CashflowSankey } from '../../../components/charts/CashflowSankey';
import { MonthPicker } from '../../../components/ui/DatePicker';
import { useUiStore } from '../../../stores/ui-store';

describe('v3.0.1 CashflowPage Category Bars Dark Mode Visibility', () => {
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
    document.documentElement.classList.remove('dark');
    document.documentElement.removeAttribute('data-theme');
    vi.restoreAllMocks();
    useUiStore.setState({ theme: 'light', privacyMode: false, scope: 'household' });
  });

  it('renders high-contrast Category Bars, visible tracks, and share percentages under dark mode', async () => {
    useUiStore.setState({ theme: 'dark', privacyMode: false, scope: 'household' });
    document.documentElement.classList.add('dark');
    document.documentElement.setAttribute('data-theme', 'dark');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/cashflow/summary')) {
        return new Response(
          JSON.stringify({
            month: '2026-11',
            data_source: 'actuals',
            income_minor: 2_000_000,
            expense_minor: -1_000_000,
            net_cashflow_minor: 1_000_000,
            savings_rate_bps: 5000,
            by_category: [
              { category_id: 'c-1', category_name: 'Housing & Mortgage', group_type: 'expense', amount_minor: -600_000 },
              { category_id: 'c-2', category_name: 'Groceries & Dining', group_type: 'expense', amount_minor: -400_000 },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/budgets/flex')) {
        return new Response(
          JSON.stringify({
            month: '2026-11',
            scope: 'household',
            days_in_month: 30,
            day_of_month: 15,
            expected_pace_bps: 5000,
            expected_income_minor: 2_000_000,
            actual_income_minor: 2_000_000,
            total_budgeted_minor: 1_000_000,
            total_spent_minor: 1_000_000,
            flexible_target_minor: 400_000,
            flexible_spent_minor: 400_000,
            safe_to_spend_minor: 0,
            buckets: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/audit')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            month: '2026-11',
            period_start: '2026-11-01',
            period_end: '2026-11-30',
            status: 'healthy',
            checks_passed: 6,
            checks_total: 6,
            flags: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [],
            fixed_expenses: [],
            everyday_expenses: { low_minor: 0, typical_minor: 0, high_minor: 0, categories: [] },
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              projected_monthly_savings_low_minor: 0,
              projected_monthly_savings_typical_minor: 0,
              projected_monthly_savings_high_minor: 0,
              savings_rate_typical_bps: 0,
            },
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
          <CashflowPage />
        </QueryClientProvider>,
      );

      fireEvent.click(screen.getByText('Category Bars'));

      const container = await screen.findByTestId('cashflow-category-bars');
      expect(container).toBeInTheDocument();

      const row0 = await screen.findByTestId('category-bar-row-0');
      expect(row0).toHaveTextContent('Housing & Mortgage');
      expect(row0).toHaveTextContent('60.0%');
      expect(row0).toHaveTextContent('$6,000');

      const row1 = screen.getByTestId('category-bar-row-1');
      expect(row1).toHaveTextContent('Groceries & Dining');
      expect(row1).toHaveTextContent('40.0%');
      expect(row1).toHaveTextContent('$4,000');

      const track0 = screen.getByTestId('category-bar-track-0');
      expect(track0).toHaveStyle({
        backgroundColor: 'var(--bar-track-bg)',
        borderColor: 'var(--bar-track-border)',
      });
      const fill0 = screen.getByTestId('category-bar-fill-0');
      expect(fill0).toHaveStyle({ width: '100%', backgroundColor: 'var(--chart-1)' });

      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(row0).not.toHaveTextContent('$6,000');
    } finally {
      qc.clear();
    }
  });

  it('v3.3.1: caps Monthly Plan CashflowSankey fallback percentages at <= 100% when hub exceeds income_minor', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <CashflowSankey
            scope="household"
            includeTransfers={false}
            onNavigate={vi.fn()}
            summary={{
              month: 'plan',
              data_source: 'plan',
              income_minor: 1_500_000,
              income_total_minor: 1_500_000,
              expense_minor: -2_000_000,
              net_cashflow_minor: -500_000,
              savings_rate_bps: 0,
              by_category: [],
              sankey_nodes: [
                {
                  id: 'in-salary',
                  label: 'Salary',
                  level: 0,
                  kind: 'income',
                  amount_minor: 1_500_000,
                  color: '#10B981',
                },
                {
                  id: 'in-savings-tap',
                  label: 'Savings Draw',
                  level: 0,
                  kind: 'income',
                  amount_minor: 1_000_000,
                  color: '#3B82F6',
                },
                {
                  id: 'hub',
                  label: 'Total Plan Pool',
                  level: 1,
                  kind: 'hub',
                  amount_minor: 2_500_000,
                  color: '#6366F1',
                },
                {
                  id: 'out-housing',
                  label: 'Housing',
                  level: 2,
                  kind: 'expense',
                  amount_minor: 2_500_000,
                  color: '#F59E0B',
                },
              ],
              sankey_links: [
                { source: 'in-salary', target: 'hub', amount_minor: 1_500_000 },
                { source: 'in-savings-tap', target: 'hub', amount_minor: 1_000_000 },
                { source: 'hub', target: 'out-housing', amount_minor: 2_500_000 },
              ],
            }}
          />
        </QueryClientProvider>,
      );

      const text = container.textContent ?? '';
      const pctMatches = [...text.matchAll(/(\d+(?:\.\d+)?)%/g)].map((m) => Number(m[1]));
      expect(pctMatches.length).toBeGreaterThan(0);
      for (const pct of pctMatches) {
        expect(pct).toBeLessThanOrEqual(100);
      }
      expect(text).toContain('100.0%');
      expect(text).toContain('60.0%');
      expect(text).toContain('40.0%');
      expect(text).not.toContain('166.7%');
    } finally {
      qc.clear();
    }
  });

  it('v3.16.0: keeps selected month on Monthly -> Quarterly -> Annual transitions and renders W-2 / YTD badge', async () => {
    const requestedUrls: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/cashflow/summary')) {
        requestedUrls.push(url);
        return new Response(
          JSON.stringify({
            month: '2026-07',
            data_source: 'actuals',
            income_source: 'ytd_paystubs',
            period_months: 1,
            income_minor: 1_800_000,
            expense_minor: -800_000,
            net_cashflow_minor: 1_000_000,
            savings_rate_bps: 5556,
            by_category: [
              { category_id: 'c-1', category_name: 'Housing', group_type: 'expense', amount_minor: -800_000 },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/budgets/flex')) {
        return new Response(
          JSON.stringify({
            month: '2026-07',
            scope: 'household',
            days_in_month: 31,
            day_of_month: 15,
            expected_pace_bps: 5000,
            expected_income_minor: 1_800_000,
            actual_income_minor: 1_800_000,
            total_budgeted_minor: 800_000,
            total_spent_minor: 800_000,
            flexible_target_minor: 300_000,
            flexible_spent_minor: 300_000,
            safe_to_spend_minor: 0,
            buckets: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/audit')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            month: '2026-07',
            period_start: '2026-07-01',
            period_end: '2026-07-31',
            status: 'healthy',
            checks_passed: 6,
            checks_total: 6,
            flags: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [],
            fixed_expenses: [],
            everyday_expenses: { low_minor: 0, typical_minor: 0, high_minor: 0, categories: [] },
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              projected_monthly_savings_low_minor: 0,
              projected_monthly_savings_typical_minor: 0,
              projected_monthly_savings_high_minor: 0,
              savings_rate_typical_bps: 0,
            },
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
          <CashflowPage />
        </QueryClientProvider>,
      );

      fireEvent.click(screen.getByText('Category Bars'));
      expect(await screen.findByTestId('cashflow-ytd-badge')).toHaveTextContent('W-2 / YTD');

      const initialUrl = requestedUrls[0] ?? '';
      const initialMonth = new URLSearchParams(initialUrl.split('?')[1] ?? '').get('month');
      expect(initialMonth).toBeTruthy();

      fireEvent.click(screen.getByRole('radio', { name: 'Quarterly' }));
      fireEvent.click(screen.getByRole('radio', { name: 'Annual' }));

      await act(async () => {
        await new Promise((r) => setTimeout(r, 20));
      });

      const hasQuarterlySameMonth = requestedUrls.some(
        (u) => u.includes(`month=${initialMonth}`) && u.includes('months=3'),
      );
      const hasAnnualSameMonth = requestedUrls.some(
        (u) => u.includes(`month=${initialMonth}`) && u.includes('months=12'),
      );
      expect(hasQuarterlySameMonth).toBe(true);
      expect(hasAnnualSameMonth).toBe(true);
    } finally {
      qc.clear();
    }
  });

  it('v3.16.1: disables out-of-coverage months in MonthPicker and gates durations by data_coverage', async () => {
    const onMonthChange = vi.fn();
    render(<MonthPicker value="2026-10" minMonth="2026-09" onChange={onMonthChange} testId="cov-mp" />);
    fireEvent.click(screen.getByTestId('cov-mp'));
    const augBtn = screen.getByTestId('monthpicker-month-2026-08');
    const sepBtn = screen.getByTestId('monthpicker-month-2026-09');
    expect(augBtn).toBeDisabled();
    expect(sepBtn).not.toBeDisabled();
    fireEvent.click(augBtn);
    expect(onMonthChange).not.toHaveBeenCalled();
    fireEvent.click(sepBtn);
    expect(onMonthChange).toHaveBeenCalledWith('2026-09');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/cashflow/summary')) {
        return new Response(
          JSON.stringify({
            month: '2026-12',
            data_source: 'actuals',
            income_source: 'ytd_paystubs',
            period_months: 1,
            data_coverage: {
              earliest_valid_month: '2026-09',
              latest_valid_month: '2026-12',
              available_months_through_selected: 4,
            },
            income_minor: 1_800_000,
            expense_minor: -800_000,
            net_cashflow_minor: 1_000_000,
            savings_rate_bps: 5556,
            by_category: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/budgets/flex')) {
        return new Response(
          JSON.stringify({
            month: '2026-12',
            scope: 'household',
            days_in_month: 31,
            day_of_month: 15,
            expected_pace_bps: 5000,
            expected_income_minor: 1_800_000,
            actual_income_minor: 1_800_000,
            total_budgeted_minor: 800_000,
            total_spent_minor: 800_000,
            flexible_target_minor: 300_000,
            flexible_spent_minor: 300_000,
            safe_to_spend_minor: 0,
            buckets: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/audit')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            month: '2026-12',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            status: 'healthy',
            checks_passed: 6,
            checks_total: 6,
            flags: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [],
            fixed_expenses: [],
            everyday_expenses: { low_minor: 0, typical_minor: 0, high_minor: 0, categories: [] },
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              projected_monthly_savings_low_minor: 0,
              projected_monthly_savings_typical_minor: 0,
              projected_monthly_savings_high_minor: 0,
              savings_rate_typical_bps: 0,
            },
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
          <CashflowPage />
        </QueryClientProvider>,
      );

      fireEvent.click(screen.getByText('Cashflow Sankey'));
      const tfSelect = await screen.findByLabelText('Cashflow Sankey timeframe');
      const opt3m = tfSelect.querySelector('option[value="3m"]') as HTMLOptionElement;
      const opt6m = tfSelect.querySelector('option[value="6m"]') as HTMLOptionElement;
      const opt1y = tfSelect.querySelector('option[value="1y"]') as HTMLOptionElement;
      await waitFor(() => {
        expect(opt6m.disabled).toBe(true);
      });
      expect(opt3m.disabled).toBe(false);
      expect(opt1y.disabled).toBe(true);

      fireEvent.click(screen.getByText('Category Bars'));
      expect(screen.getByRole('radio', { name: 'Quarterly' })).not.toBeDisabled();
      expect(screen.getByRole('radio', { name: 'Annual' })).toBeDisabled();
    } finally {
      qc.clear();
    }
  });
});
