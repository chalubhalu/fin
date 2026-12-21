import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi, afterEach } from 'vitest';
import { CashflowSankey } from '../CashflowSankey';
import type { CashflowSummary } from '../../../types/api';

const SAMPLE_SUMMARY: CashflowSummary = {
  month: '2026-10',
  income_minor: 1500000,
  income_total_minor: 1500000,
  expense_minor: -900000,
  net_cashflow_minor: 600000,
  savings_rate_bps: 4000,
  by_category: [
    {
      category_id: 'c-rent',
      category_name: 'Housing & Rent',
      group_type: 'expense',
      amount_minor: -450000,
    },
    {
      category_id: 'c-food',
      category_name: 'Groceries',
      group_type: 'expense',
      amount_minor: -200000,
    },
  ],
  sankey_nodes: [
    { id: 'income-salary', label: 'Salary', level: 0, amount_minor: 1500000, pct_of_income_bps: 10000, kind: 'income', color: '#10B981' },
    { id: 'hub-inflow', label: 'Total Inflow', level: 1, amount_minor: 1500000, pct_of_income_bps: 10000, kind: 'hub', color: '#059669' },
    { id: 'grp-housing', label: 'Housing', level: 2, amount_minor: 450000, pct_of_income_bps: 3000, kind: 'group', color: '#F97316' },
    { id: 'cat-rent', label: 'Housing & Rent', level: 3, amount_minor: 450000, pct_of_income_bps: 3000, kind: 'category', color: '#EA580C', category_ids: ['c-rent'] },
    { id: 'savings-net', label: 'Net Savings', level: 2, amount_minor: 600000, pct_of_income_bps: 4000, kind: 'savings', color: '#2563EB' },
  ],
  sankey_links: [
    { source: 'income-salary', target: 'hub-inflow', amount_minor: 1500000 },
    { source: 'hub-inflow', target: 'grp-housing', amount_minor: 450000 },
    { source: 'grp-housing', target: 'cat-rent', amount_minor: 450000 },
    { source: 'hub-inflow', target: 'savings-net', amount_minor: 600000 },
  ],
};

function mockMobileMatchMedia(matches: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.includes('max-width: 639px') ? matches : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe('CashflowSankey mobile & label hardening', () => {
  const originalMatchMedia = window.matchMedia;

  afterEach(() => {
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
  });

  it('defaults to touch-friendly Flow List on <640px and switches cleanly to Chart and overflow-x-auto Table', () => {
    mockMobileMatchMedia(true);
    render(<CashflowSankey summary={SAMPLE_SUMMARY} />);

    // Default mobile view is Flow List, zoom controls hidden
    expect(screen.getByTestId('sankey-mobile-flow')).toBeInTheDocument();
    expect(screen.queryByTestId('sankey-canvas-zoom-in')).not.toBeInTheDocument();
    expect(screen.getByTestId('sankey-mobile-flow')).toHaveTextContent('of total flow');

    // Tapping a drillable node in Flow List selects it
    fireEvent.click(screen.getByTestId('sankey-mobile-node-grp-housing'));
    expect(screen.getByTestId('sankey-drilldown-reset')).toHaveTextContent('Viewing Housing breakdown');

    // Switching to Chart shows swipe hint and SVG
    fireEvent.click(screen.getByTestId('sankey-mobile-tab-chart'));
    expect(screen.getByTestId('sankey-mobile-chart-hint')).toHaveTextContent('Swipe sideways to explore chart');
    expect(screen.getByTestId('sankey-canvas-zoom-in')).toBeInTheDocument();

    // Switching to Table wraps table in overflow-x-auto
    fireEvent.click(screen.getByTestId('sankey-mobile-tab-table'));
    const table = screen.getByRole('table');
    expect(table.parentElement?.className).toContain('overflow-x-auto');
  });

  it('uses "of total flow" wording and renders active node pill in top-layer SVG group on desktop', () => {
    mockMobileMatchMedia(false);
    render(<CashflowSankey summary={SAMPLE_SUMMARY} />);

    const housingNode = screen.getByTestId('sankey-node-grp-housing');
    fireEvent.mouseEnter(housingNode);
    expect(screen.getByTestId('sankey-node-tooltip')).toHaveTextContent('of total flow');
    expect(screen.getByTestId('sankey-active-label-layer')).toHaveTextContent('Housing');
  });
});
