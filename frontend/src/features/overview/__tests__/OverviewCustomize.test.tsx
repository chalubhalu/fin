import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { OverviewPage } from '../OverviewPage';
import { DEFAULT_DASHBOARD_ORDER, useUiStore } from '../../../stores/ui-store';

function mockOverviewApi(historyRequests?: string[]) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
    if (url.includes('/api/v1/net-worth/summary')) {
      return new Response(
        JSON.stringify({
          scope: 'household',
          currency: 'USD',
          assets_minor: 50_000_000,
          liabilities_minor: 10_000_000,
          net_worth_minor: 40_000_000,
          delta_30d_minor: 500_000,
          as_of: '2026-11-29T00:00:00Z',
          account_count: 3,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/net-worth/realtime')) {
      return new Response(
        JSON.stringify({
          scope: 'household',
          currency: 'USD',
          net_worth_minor: 40_000_000,
          assets_minor: 50_000_000,
          liabilities_minor: 10_000_000,
          day_change_minor: 0,
          live_priced_count: 0,
          untracked_accounts: [],
          crash_anomalies: [],
          accounts: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/net-worth/history')) {
      historyRequests?.push(url);
      return new Response(
        JSON.stringify({ scope: 'household', range: '1Y', points: [], projected_points: [] }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/accounts')) {
      return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.includes('/api/v1/portfolio/summary')) {
      return new Response(
        JSON.stringify({
          scope: 'household',
          total_value_minor: 0,
          total_cost_basis_minor: null,
          unrealized_gain_minor: null,
          by_asset_class: [],
          by_account_class: [],
          allocation_by_asset_type: [],
          allocation_by_account_type: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/cashflow/summary')) {
      return new Response(
        JSON.stringify({
          month: '2026-11',
          data_coverage: {
            earliest_valid_month: '2026-09',
            latest_valid_month: '2026-12',
            available_months_through_selected: 4,
          },
          income_minor: 1_000_000,
          expense_minor: 600_000,
          net_cashflow_minor: 400_000,
          savings_rate_bps: 4000,
          by_category: [],
          sankey_nodes: [],
          sankey_links: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/transactions')) {
      return new Response(JSON.stringify({ items: [], total: 0 }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.includes('/api/v1/advisor/recommendations')) {
      return new Response(
        JSON.stringify({
          scope: 'household',
          generated_at: '2026-11-29T00:00:00Z',
          disclaimer: 'Test',
          health_score: 90,
          health_grade: 'A',
          recommendations: [],
          goals: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url.includes('/api/v1/events/upcoming')) {
      return new Response(JSON.stringify({ scope: 'household', events: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.includes('/api/v1/actions/pending')) {
      return new Response(JSON.stringify({ scope: 'household', actions: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
  });
}

describe('v3.1.0 Overview Dashboard Customize Mode', () => {
  beforeEach(() => {
    useUiStore.getState().setDashboardCustomizeMode(false);
    useUiStore.getState().resetDashboardLayout();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.getState().setDashboardCustomizeMode(false);
    useUiStore.getState().resetDashboardLayout();
  });

  it('reorders, hides, restores widgets and resets layout with SEC-08 widget IDs only', async () => {
    const historyRequests: string[] = [];
    mockOverviewApi(historyRequests);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={vi.fn()} />
        </QueryClientProvider>,
      );

      const getRenderedOrder = () =>
        Array.from(container.querySelectorAll('[data-widget-id]')).map((el) =>
          el.getAttribute('data-widget-id'),
        );

      expect(getRenderedOrder()).toEqual([...DEFAULT_DASHBOARD_ORDER]);

      // v3.14.2: Customize button and Reset Layout toolbar are hidden on Home by default
      expect(screen.queryByTestId('customize-dashboard-btn')).toBeNull();
      expect(screen.queryByTestId('reset-dashboard-layout-btn')).toBeNull();

      // Trigger customize mode via store (as More sheet / sidebar Customize Dashboard does)
      act(() => {
        useUiStore.getState().setDashboardCustomizeMode(true);
      });
      expect(screen.getByTestId('customize-dashboard-btn')).toHaveTextContent('Done Customizing');
      expect(screen.getByTestId('hidden-widgets-tray')).toBeInTheDocument();

      // Move cashflow_snapshot up to position 0
      fireEvent.click(screen.getByTestId('widget-move-up-cashflow_snapshot'));
      expect(getRenderedOrder()[0]).toBe('cashflow_snapshot');
      expect(getRenderedOrder()[1]).toBe('net_worth');
      expect(useUiStore.getState().dashboardOrder[0]).toBe('cashflow_snapshot');

      // Hide portfolio_summary and verify it moves into Hidden Widgets tray
      fireEvent.click(screen.getByTestId('widget-hide-portfolio_summary'));
      expect(screen.queryByTestId('dashboard-widget-portfolio_summary')).toBeNull();
      expect(useUiStore.getState().hiddenDashboardWidgets).toContain('portfolio_summary');

      // Restore portfolio_summary in 1 click
      fireEvent.click(screen.getByTestId('widget-restore-portfolio_summary'));
      expect(screen.getByTestId('dashboard-widget-portfolio_summary')).toBeInTheDocument();
      expect(useUiStore.getState().hiddenDashboardWidgets).not.toContain('portfolio_summary');

      // Drag-and-drop reordering in Customize Mode (move accounts_overview before cashflow_snapshot)
      expect(screen.getByTestId('widget-drag-handle-accounts_overview')).toBeInTheDocument();
      const sourceWidget = screen.getByTestId('dashboard-widget-accounts_overview');
      const targetWidget = screen.getByTestId('dashboard-widget-cashflow_snapshot');
      expect(sourceWidget).toHaveAttribute('draggable', 'true');
      const transfer = {
        data: {} as Record<string, string>,
        effectAllowed: 'move',
        setData(k: string, v: string) {
          this.data[k] = v;
        },
        getData(k: string) {
          return this.data[k] ?? '';
        },
      };
      fireEvent.dragStart(sourceWidget, { dataTransfer: transfer });
      fireEvent.dragOver(targetWidget, { dataTransfer: transfer });
      fireEvent.drop(targetWidget, { dataTransfer: transfer });
      fireEvent.dragEnd(sourceWidget);
      expect(getRenderedOrder()[0]).toBe('accounts_overview');

      // Reset layout restores default order
      fireEvent.click(screen.getByTestId('reset-dashboard-layout-btn'));
      expect(getRenderedOrder()).toEqual([...DEFAULT_DASHBOARD_ORDER]);

      // Done Customizing exits customize mode and hides the toolbar again
      fireEvent.click(screen.getByTestId('customize-dashboard-btn'));
      expect(useUiStore.getState().dashboardCustomizeMode).toBe(false);
      expect(screen.queryByTestId('customize-dashboard-btn')).toBeNull();

      // SEC-08 check: fin-ui-prefs persists only widget IDs, no financial values
      const rawPrefs = localStorage.getItem('fin-ui-prefs') ?? '';
      expect(rawPrefs).toContain('dashboardOrder');
      expect(rawPrefs).not.toContain('40000000');

      // v3.2.1 Clean Hero + Range bar below chart + collapsible mobile chart options drawer
      expect(await screen.findByTestId('hero-net-worth')).toBeInTheDocument();
      const rangeBar = screen.getByTestId('net-worth-range-selector');
      for (const lbl of ['Today', '1W', '1M', '3M', '1Y', '5Y', 'ALL']) {
        expect(rangeBar).toHaveTextContent(lbl);
      }
      const toggleBtn = screen.getByTestId('nw-mobile-controls-toggle');
      const drawer = screen.getByTestId('nw-chart-controls-drawer');
      expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');
      expect(drawer.className).toContain('hidden');
      expect(drawer.className).not.toContain('md:flex');

      fireEvent.click(toggleBtn);
      expect(toggleBtn).toHaveAttribute('aria-expanded', 'true');
      expect(drawer.className).toContain('flex');
      fireEvent.click(toggleBtn);
      expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');

      // v3.12.0: Account-type gauge removed
      expect(screen.queryByTestId('gauge-account-type')).toBeNull();

      // v3.16.0: Cash Flow MonthPicker & Duration Select are visible upfront without clicking Options
      expect(screen.getByTestId('overview-cf-month-picker')).toBeInTheDocument();
      const cfSelect = screen.getByLabelText('Cash flow timeframe');
      expect(cfSelect).toBeInTheDocument();
      await waitFor(() => {
        expect((cfSelect.querySelector('option[value="6m"]') as HTMLOptionElement).disabled).toBe(true);
      });
      expect((cfSelect.querySelector('option[value="3m"]') as HTMLOptionElement).disabled).toBe(false);
      expect((cfSelect.querySelector('option[value="1y"]') as HTMLOptionElement).disabled).toBe(true);
      expect(screen.queryByTestId('overview-cf-options-drawer')).toBeNull();

      fireEvent.click(screen.getByTestId('overview-cf-options-toggle'));
      const cfDrawer = screen.getByTestId('overview-cf-options-drawer');
      expect(cfDrawer).toHaveTextContent('Include transfers');
      expect(cfDrawer).toHaveTextContent('Expense history starts September 2026');
      expect(screen.getByTestId('overview-cf-modeler-link')).toHaveTextContent('Open Modeler');
      // v3.17.1: Strictly 1 net-worth/history request fires on mount (no 6-range burst)
      expect(historyRequests).toHaveLength(1);
    } finally {
      qc.clear();
    }
  });
});
