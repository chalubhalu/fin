import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CreditPage } from '../CreditPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.22.0 CreditPage Multi-Bureau Rating & Tradeline Linking', () => {
  it('renders 3-bureau score cards, masks tradelines in privacyMode, and performs 1-click Link & Setup New Account', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const postCalls: Array<{ url: string; body: unknown }> = [];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.includes('/api/v1/credit/accounts/tl-2/create-account')) {
        postCalls.push({ url, body: null });
        return new Response(JSON.stringify({ status: 'created' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.includes('/api/v1/credit/accounts/tl-1/link')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        postCalls.push({ url, body });
        return new Response(JSON.stringify({ status: 'linked' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/credit/scores')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        postCalls.push({ url, body });
        return new Response(JSON.stringify({ id: 'sc-new', ...body }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acct-chase-cc',
                institution_id: 'chase',
                name: 'Chase Sapphire Reserve',
                mask_last4: '4321',
                account_class: 'credit',
                account_subtype: 'credit_card',
                is_liability: true,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                current_balance_minor: 240000,
                attributed_balance_minor: 240000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: '2026-11-29T00:00:00Z',
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/credit/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            composite_score: 802,
            unlinked_count: 2,
            latest_scores: {
              experian: {
                id: 'sc-exp',
                bureau: 'experian',
                score: 805,
                score_model: 'FICO Score 8',
                as_of_date: '2026-11-28',
                utilization_bps: 320,
                on_time_payment_bps: 10000,
                derogatory_marks: 0,
                hard_inquiries: 1,
              },
              equifax: {
                id: 'sc-eqf',
                bureau: 'equifax',
                score: 798,
                score_model: 'FICO Score 8',
                as_of_date: '2026-11-28',
                utilization_bps: 320,
                on_time_payment_bps: 10000,
                derogatory_marks: 0,
                hard_inquiries: 0,
              },
              transunion: {
                id: 'sc-tu',
                bureau: 'transunion',
                score: 803,
                score_model: 'VantageScore 3.0',
                as_of_date: '2026-11-28',
                utilization_bps: 350,
                on_time_payment_bps: 10000,
                derogatory_marks: 0,
                hard_inquiries: 1,
              },
            },
            accounts: [
              {
                id: 'tl-1',
                bureau: 'experian',
                creditor_name: 'Chase Sapphire Reserve',
                account_type: 'credit_card',
                last4: '4321',
                reported_balance_minor: 240000,
                credit_limit_minor: 3500000,
                status: 'open',
                linked_account_id: null,
                suggested_account_id: 'acct-chase-cc',
                suggested_account_name: 'Chase Sapphire Reserve',
              },
              {
                id: 'tl-2',
                bureau: 'equifax',
                creditor_name: 'Auto Finance Credit Union',
                account_type: 'auto_loan',
                last4: '9988',
                reported_balance_minor: 1850000,
                credit_limit_minor: 0,
                status: 'open',
                linked_account_id: null,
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
          <CreditPage />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('credit-composite-score')).toHaveTextContent('Composite 802');
      expect(screen.getByTestId('credit-bureau-card-experian')).toHaveTextContent('805');
      expect(screen.getByTestId('credit-bureau-card-equifax')).toHaveTextContent('798');
      expect(screen.getByTestId('credit-bureau-card-transunion')).toHaveTextContent('803');

      const table = screen.getByTestId('credit-accounts-table');
      expect(table).toHaveTextContent('Chase Sapphire Reserve');
      expect(table).toHaveTextContent('$2,400');
      expect(table).toHaveTextContent('$35,000');

      // Privacy Mode redacts balances and last4
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(table).toHaveTextContent('$•••,•••');
      expect(table).not.toHaveTextContent('$2,400');
      expect(table).not.toHaveTextContent('4321');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });

      // 1-click Link to Existing
      fireEvent.click(screen.getByTestId('credit-link-acct-tl-1'));
      await waitFor(() => {
        expect(postCalls.some((c) => c.url.includes('/api/v1/credit/accounts/tl-1/link'))).toBe(true);
      });
      expect(postCalls.find((c) => c.url.includes('tl-1/link'))?.body).toEqual({
        account_id: 'acct-chase-cc',
      });

      // 1-click Setup New Account
      fireEvent.click(screen.getByTestId('credit-create-acct-tl-2'));
      await waitFor(() => {
        expect(postCalls.some((c) => c.url.includes('/api/v1/credit/accounts/tl-2/create-account'))).toBe(
          true,
        );
      });

      // Log Bureau Score form
      fireEvent.click(screen.getByTestId('toggle-log-score-btn'));
      expect(screen.getByTestId('log-credit-score-form')).toBeInTheDocument();
      fireEvent.change(screen.getByPlaceholderText('785'), { target: { value: '785' } });
      fireEvent.click(screen.getByRole('button', { name: 'Save Score' }));
      await waitFor(() => {
        expect(postCalls.some((c) => c.url.endsWith('/api/v1/credit/scores'))).toBe(true);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
