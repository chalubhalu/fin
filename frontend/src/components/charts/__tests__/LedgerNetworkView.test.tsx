import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { LedgerNetworkView } from '../LedgerNetworkView';
import type { LedgerNetworkResponse } from '../../../types/api';

const SAMPLE_DATA: LedgerNetworkResponse = {
  scope: 'household',
  start_date: '2026-11-01',
  end_date: '2026-11-30',
  nodes: [
    {
      id: 'ext-in:salary',
      label: 'Salary & Payroll',
      party: 'external',
      role: 'external_source',
      account_id: null,
      ledger_coverage: null,
      tx_count: 2,
      opening_balance_minor: null,
      closing_balance_minor: null,
      balance_delta_minor: null,
      external_in_minor: 0,
      internal_in_minor: 0,
      internal_out_minor: 0,
      external_out_minor: 1000000,
      ledger_net_flow_minor: -1000000,
      variance_minor: null,
      variance_reason: null,
    },
    {
      id: 'int:acc-chk',
      label: 'SFCU Checking',
      party: 'internal',
      role: 'depository',
      account_id: 'acc-chk',
      institution_name: 'SFCU',
      account_class: 'depository',
      account_subtype: 'checking',
      is_liability: false,
      ledger_coverage: 'full',
      tx_count: 4,
      opening_balance_minor: 500000,
      closing_balance_minor: 900000,
      balance_delta_minor: 400000,
      external_in_minor: 1000000,
      internal_in_minor: 0,
      internal_out_minor: 600000,
      external_out_minor: 0,
      ledger_net_flow_minor: 400000,
      variance_minor: 0,
      variance_reason: null,
    },
    {
      id: 'int:acc-brok',
      label: 'Schwab Brokerage',
      party: 'internal',
      role: 'investment',
      account_id: 'acc-brok',
      institution_name: 'Charles Schwab',
      account_class: 'investment',
      account_subtype: 'brokerage',
      is_liability: false,
      ledger_coverage: 'balance_only',
      tx_count: 0,
      opening_balance_minor: 5000000,
      closing_balance_minor: 5200000,
      balance_delta_minor: 200000,
      external_in_minor: 0,
      internal_in_minor: 0,
      internal_out_minor: 0,
      external_out_minor: 0,
      ledger_net_flow_minor: 0,
      variance_minor: 200000,
      variance_reason: 'Balance-only account (0 synced transactions)',
    },
    {
      id: 'ext-out:dining',
      label: 'Food & Dining',
      party: 'external',
      role: 'external_destination',
      account_id: null,
      ledger_coverage: null,
      tx_count: 1,
      opening_balance_minor: null,
      closing_balance_minor: null,
      balance_delta_minor: null,
      external_in_minor: 150000,
      internal_in_minor: 0,
      internal_out_minor: 0,
      external_out_minor: 0,
      ledger_net_flow_minor: 150000,
      variance_minor: null,
      variance_reason: null,
    },
  ],
  edges: [
    {
      id: 'e-pay',
      source_id: 'ext-in:salary',
      target_id: 'int:acc-chk',
      source_label: 'Salary & Payroll',
      target_label: 'SFCU Checking',
      source_party: 'external',
      target_party: 'internal',
      edge_kind: 'external_inflow',
      reconciled: true,
      amount_minor: 1000000,
      tx_count: 2,
      tx_ids: ['tx-1', 'tx-2'],
      note: null,
    },
    {
      id: 'e-gap',
      source_id: 'int:acc-chk',
      target_id: 'int:acc-brok',
      source_label: 'SFCU Checking',
      target_label: 'Schwab Brokerage',
      source_party: 'internal',
      target_party: 'internal',
      edge_kind: 'internal_one_sided',
      reconciled: false,
      amount_minor: 600000,
      tx_count: 1,
      tx_ids: ['tx-3'],
      note: 'Missing credit leg on Schwab Brokerage',
    },
  ],
  reconciliation: {
    external_inflows_minor: 1000000,
    external_outflows_minor: 150000,
    net_external_cashflow_minor: 850000,
    internal_paired_volume_minor: 0,
    internal_one_sided_out_minor: 600000,
    internal_one_sided_in_minor: 0,
    unmatched_transfer_gap_minor: 600000,
    total_ledger_net_flow_minor: 400000,
    total_depository_credit_variance_minor: 0,
    accounts_total: 2,
    accounts_with_ledger: 1,
    accounts_balance_only: 1,
    equity_trades_excluded_count: 3,
    is_balanced: false,
  },
};

describe('v2.10.0 LedgerNetworkView', () => {
  it('renders Internal vs External badges, one-sided gap status, and Account Ledger Proof table', () => {
    render(<LedgerNetworkView data={SAMPLE_DATA} />);

    expect(screen.getByTestId('ledger-network-view')).toBeInTheDocument();
    expect(screen.getByTestId('kpi-internal-transfers')).toHaveTextContent('Gap: +$6,000');
    expect(screen.getByTestId('kpi-ledger-variance')).toHaveTextContent('$0.00 Balanced');

    // SVG node badges
    expect(screen.getByTestId('ledger-node-int:acc-chk')).toHaveTextContent('INTERNAL');
    expect(screen.getByTestId('ledger-node-ext-in:salary')).toHaveTextContent('EXTERNAL');

    // Click one-sided edge to inspect note
    fireEvent.click(screen.getByTestId('ledger-edge-e-gap'));
    const inspector = screen.getByTestId('ledger-network-inspector');
    expect(inspector).toHaveTextContent('Unreconciled');
    expect(inspector).toHaveTextContent('Missing credit leg on Schwab Brokerage');

    // Account Ledger Proof table rows & filter
    const table = screen.getByTestId('ledger-proof-table');
    expect(table).toHaveTextContent('SFCU Checking');
    expect(table).toHaveTextContent('Schwab Brokerage');
    expect(table).toHaveTextContent('Balance-only account (0 synced transactions)');

    fireEvent.click(screen.getByRole('button', { name: 'Gaps / Balance-Only' }));
    expect(table).not.toHaveTextContent('SFCU Checking');
    expect(table).toHaveTextContent('Schwab Brokerage');

    // Toggle to Cards list and verify grouped accounts update inspector on tap
    fireEvent.click(screen.getByTestId('ledger-network-mobile-toggle'));
    const mobileList = screen.getByTestId('ledger-network-mobile-list');
    expect(mobileList).toHaveTextContent('Internal Accounts');
    expect(mobileList).toHaveTextContent('External Counterparties');
    fireEvent.click(screen.getByRole('button', { name: /SFCU Checking/i }));
    expect(inspector).toHaveTextContent('SFCU Checking');
  });
});
