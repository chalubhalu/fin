import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { CashflowHealthBanner } from '../CashflowHealthBanner';
import type { CashflowAuditResponse } from '../../../types/api';

describe('v2.15.0 CashflowHealthBanner', () => {
  it('renders healthy badge when all integrity checks pass', () => {
    const audit: CashflowAuditResponse = {
      scope: 'household',
      month: '2026-11',
      period_start: '2026-11-01',
      period_end: '2026-12-01',
      status: 'healthy',
      checks_passed: 6,
      checks_total: 6,
      flags: [],
    };
    render(<CashflowHealthBanner audit={audit} />);
    expect(screen.getByTestId('cashflow-health-healthy')).toHaveTextContent(
      'All 6 integrity checks passed',
    );
  });

  it('expands attention flags and triggers action callback', () => {
    const onAction = vi.fn();
    const audit: CashflowAuditResponse = {
      scope: 'household',
      month: '2026-11',
      period_start: '2026-11-01',
      period_end: '2026-12-01',
      status: 'attention',
      checks_passed: 4,
      checks_total: 6,
      flags: [
        {
          code: 'UNCATEGORIZED_SPEND',
          severity: 'warning',
          title: 'Uncategorized outflows detected',
          detail: '2 external outflows lack a category in this period.',
          amount_minor: 14500,
          count: 2,
          action_route: '/transactions?category_id=__uncategorized__',
          action_label: 'Categorize Transactions',
        },
        {
          code: 'BALANCE_ONLY_ACCOUNTS',
          severity: 'info',
          title: 'Balance-only account without transactions',
          detail: 'my529 has a balance but 0 transactions in this window.',
          amount_minor: null,
          count: 1,
          action_route: '/accounts',
          action_label: 'Upload Statement / Sync',
        },
      ],
    };

    render(<CashflowHealthBanner audit={audit} onAction={onAction} />);
    const toggle = screen.getByTestId('cashflow-health-toggle');
    expect(toggle).toHaveTextContent('Data Health: 2 items to review (4/6 checks passed)');

    expect(screen.queryByText('Uncategorized outflows detected')).toBeNull();
    fireEvent.click(toggle);

    expect(screen.getByText('Uncategorized outflows detected')).toBeInTheDocument();
    expect(screen.getByText('2 external outflows lack a category in this period.')).toBeInTheDocument();
    expect(screen.getByText('$145.00')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Categorize Transactions' }));
    expect(onAction).toHaveBeenCalledWith('/transactions?category_id=__uncategorized__');
  });
});
