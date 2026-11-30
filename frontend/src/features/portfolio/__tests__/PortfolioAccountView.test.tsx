import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { PortfolioAccountView } from '../PortfolioAccountView';
import type { HoldingDTO, PortfolioAccountSummary } from '../../../types/api';

const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  taxable_brokerage: 'Taxable Brokerage',
  retirement: 'Retirement',
  hsa: 'HSA',
  education: '529 / Education',
  bank_accounts: 'Bank Accounts',
};

const SUMMARIES: PortfolioAccountSummary[] = [
  {
    account_id: 'acc-schwab',
    account_name: 'Schwab IRA',
    account_type: 'retirement',
    market_value_minor: 15000000,
    weight_bps: 7500,
    holdings_count: 2,
    has_complete_cost_basis: true,
    cost_basis_minor: 10000000,
    unrealized_gain_minor: 5000000,
    unrealized_gain_bps: 5000,
  },
  {
    account_id: 'acc-my529',
    account_name: 'my529 Plan',
    account_type: 'education',
    market_value_minor: 5000000,
    weight_bps: 2500,
    holdings_count: 1,
    has_complete_cost_basis: false,
    cost_basis_minor: null,
    unrealized_gain_minor: null,
    unrealized_gain_bps: null,
  },
];

const HOLDINGS: HoldingDTO[] = [
  {
    id: 'h-1',
    account_id: 'acc-schwab',
    account_name: 'Schwab IRA',
    symbol: 'VTI',
    name: 'Vanguard Total Stock ETF',
    asset_class: 'us_equity',
    quantity_decimal: '400',
    unit_price_decimal: '250.00',
    market_value_minor: 10000000,
    cost_basis_minor: 7000000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 3000000,
    unrealized_gain_bps: 4286,
    as_of: '2026-11-28',
  },
  {
    id: 'h-2',
    account_id: 'acc-schwab',
    account_name: 'Schwab IRA',
    symbol: 'VXUS',
    name: 'Vanguard Total Intl ETF',
    asset_class: 'intl_equity',
    quantity_decimal: '800',
    unit_price_decimal: '62.50',
    market_value_minor: 5000000,
    cost_basis_minor: 3000000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 2000000,
    unrealized_gain_bps: 6667,
    as_of: '2026-11-28',
  },
];

describe('v2.11.0 PortfolioAccountView', () => {
  it('renders grouped account cards and filters by account type pill', () => {
    const onSelectAccount = vi.fn();
    render(
      <PortfolioAccountView
        accountSummaries={SUMMARIES}
        holdings={HOLDINGS}
        totalPortfolioMinor={20000000}
        selectedAccountId={null}
        onSelectAccount={onSelectAccount}
        onSelectSymbol={() => {}}
        accountTypeLabels={ACCOUNT_TYPE_LABELS}
      />,
    );

    const cards = screen.getByTestId('portfolio-account-cards');
    expect(cards).toHaveTextContent('Schwab IRA');
    expect(cards).toHaveTextContent('my529 Plan');
    expect(cards).toHaveTextContent('$150,000');
    expect(cards).toHaveTextContent('+$50,000');
    expect(cards).toHaveTextContent('Balance-only');

    fireEvent.click(screen.getByRole('button', { name: '529 / Education' }));
    expect(screen.queryByTestId('account-card-acc-schwab')).toBeNull();
    expect(screen.getByTestId('account-card-acc-my529')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('inspect-account-acc-my529'));
    expect(onSelectAccount).toHaveBeenCalledWith('acc-my529');
  });

  it('renders Single Account Focus with 3 KPIs, gauge, holdings table, ticker click, and back button', () => {
    const onSelectAccount = vi.fn();
    const onSelectSymbol = vi.fn();
    render(
      <PortfolioAccountView
        accountSummaries={SUMMARIES}
        holdings={HOLDINGS}
        totalPortfolioMinor={20000000}
        selectedAccountId="acc-schwab"
        onSelectAccount={onSelectAccount}
        onSelectSymbol={onSelectSymbol}
        accountTypeLabels={ACCOUNT_TYPE_LABELS}
      />,
    );

    const focus = screen.getByTestId('portfolio-account-focus');
    expect(focus).toHaveTextContent('$150,000');
    expect(focus).toHaveTextContent('$100,000');
    expect(focus).toHaveTextContent('+$50,000');
    expect(screen.getByTestId('account-focus-gauge')).toBeInTheDocument();

    const table = screen.getByTestId('account-holdings-table');
    expect(table).toHaveTextContent('VTI');
    expect(table).toHaveTextContent('VXUS');

    fireEvent.click(screen.getByRole('button', { name: 'VTI' }));
    expect(onSelectSymbol).toHaveBeenCalledWith('VTI');

    fireEvent.click(screen.getByTestId('back-to-all-accounts'));
    expect(onSelectAccount).toHaveBeenCalledWith(null);
  });

  it('renders clean balance-only state when account has 0 itemized holdings', () => {
    render(
      <PortfolioAccountView
        accountSummaries={SUMMARIES}
        holdings={HOLDINGS}
        totalPortfolioMinor={20000000}
        selectedAccountId="acc-my529"
        onSelectAccount={() => {}}
        onSelectSymbol={() => {}}
        accountTypeLabels={ACCOUNT_TYPE_LABELS}
      />,
    );

    expect(screen.getByTestId('balance-only-account-state')).toHaveTextContent(
      'Balance-only account — no itemized holdings reported.',
    );
  });
});
