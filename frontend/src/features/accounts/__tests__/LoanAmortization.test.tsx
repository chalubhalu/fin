import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AccountsPage } from '../AccountsPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v3.2.0 AccountsPage Loan Amortization & Payoff Simulator', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false });
  });

  it('opens simulator on loan account, masks extra payment in privacy mode, and recalculates payoff & interest saved', async () => {
    useUiStore.setState({ privacyMode: true });
    const fetchUrls: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      fetchUrls.push(url);

      if (url.includes('/api/v1/accounts/acc-mortgage-1/amortization')) {
        const parsed = new URL(url, 'http://localhost');
        const extra = Number(parsed.searchParams.get('extra_monthly_minor') ?? '0');
        const accelerated = extra > 0;
        return new Response(
          JSON.stringify({
            account_id: 'acc-mortgage-1',
            principal_minor: 40_000_000,
            apr_bps: 625,
            term_months: 360,
            extra_monthly_minor: extra,
            monthly_payment_minor: 246_287,
            remaining_months: accelerated ? 255 : 360,
            payoff_date: '2056-11-01',
            accelerated_payoff_date: accelerated ? '2048-02-01' : null,
            total_interest_minor: accelerated ? 31_000_000 : 48_663_320,
            months_saved: accelerated ? 105 : 0,
            interest_saved_minor: accelerated ? 17_663_320 : 0,
            schedule: [
              {
                month: 1,
                date: '2026-12-01',
                payment_minor: 246_287 + extra,
                principal_minor: 37_954 + extra,
                interest_minor: 208_333,
                remaining_balance_minor: 40_000_000 - (37_954 + extra),
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-mortgage-1',
                institution_id: 'stanford_fcu',
                custom_institution_name: null,
                institution_display_name: 'Stanford FCU',
                logo_data_url: null,
                name: 'Home Mortgage',
                mask_last4: '1180',
                account_class: 'loan',
                account_subtype: 'mortgage',
                is_liability: true,
                ownership_scope: 'shared',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                current_balance_minor: 40_000_000,
                attributed_balance_minor: 40_000_000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
                liability_detail: {
                  liability_type: 'mortgage',
                  apr_bps: 625,
                  minimum_payment_minor: 246_287,
                  is_overdue: false,
                },
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections')) {
        return new Response(JSON.stringify({ connections: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            net_worth_minor: -40_000_000,
            accounts: [],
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
          <AccountsPage currentUserId="u-1" onOpenAdd={vi.fn()} />
        </QueryClientProvider>,
      );

      const simBtn = await screen.findByTestId('loan-amortization-btn');
      fireEvent.click(simBtn);

      expect(screen.getByTestId('loan-amortization-panel')).toBeInTheDocument();
      await screen.findByTestId('amortization-schedule-table');

      const extraInput = screen.getByTestId('amortization-extra-input') as HTMLInputElement;
      expect(extraInput.type).toBe('password');
      expect(extraInput.getAttribute('data-privacy-masked')).toBe('true');

      fireEvent.change(extraInput, { target: { value: '500' } });

      await waitFor(() => {
        expect(
          fetchUrls.some((u) => u.includes('extra_monthly_minor=50000')),
        ).toBe(true);
        expect(screen.getByTestId('amortization-months-saved')).toHaveTextContent('105 mo');
      });
    } finally {
      qc.clear();
    }
  });
});
