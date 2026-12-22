import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CashflowModeler } from '../CashflowModeler';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.17.0 CashflowModeler YTD Modeling, Citations & Overrides', () => {
  it('displays YTD modeled breakdown, opens cited document, applies modeled values, and marks user edits as overridden', async () => {
    const putBodies: Array<Record<string, unknown>> = [];
    const onNavigate = vi.fn();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'PUT' && url.includes('/api/v1/cashflow/model')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        putBodies.push(body);
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: body['income_streams'] ?? [],
            fixed_expenses: body['fixed_expenses'] ?? [],
            everyday_expenses: body['everyday_expenses'] ?? {
              low_minor: 0,
              typical_minor: 0,
              high_minor: 0,
              categories: [],
            },
            sporadic_buckets: body['sporadic_buckets'] ?? [],
            investment_allocations: body['investment_allocations'] ?? [],
            summary: {
              monthly_income_minor: 1400000,
              monthly_gross_income_minor: 2000000,
              monthly_tax_minor: 600000,
              monthly_net_income_minor: 1400000,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_allocated_investments_minor: 0,
              monthly_unallocated_cash_minor: 1400000,
              projected_monthly_savings_low_minor: 1400000,
              projected_monthly_savings_typical_minor: 1400000,
              projected_monthly_savings_high_minor: 1400000,
              savings_rate_typical_bps: 10000,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/ytd-model-suggestions')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_items: [
              {
                name: 'Base Salary',
                cadence: 'monthly',
                monthly_amount_minor: 2000000,
                effective_tax_bps: 2800,
                ytd_total_minor: 20000000,
                elapsed_months: 10,
                source_document_id: 'doc-ytd-1',
                source_document_title: 'Google Oct 2026 YTD',
                basis_label: '10 mo YTD',
              },
            ],
            contribution_items: [
              {
                label: '401(k) Pre-Tax',
                source: 'payroll_pretax',
                monthly_amount_minor: 230000,
                target_account_id: null,
                account_name: null,
                ytd_total_minor: 2300000,
                elapsed_months: 10,
                source_document_id: 'doc-ytd-1',
                source_document_title: 'Google Oct 2026 YTD',
                basis_label: '10 mo YTD',
              },
            ],
            sources: [
              {
                document_id: 'doc-ytd-1',
                title: 'Google Oct 2026 YTD',
                pay_date: '2026-10-31',
                tax_year: 2026,
                elapsed_months: 10,
              },
            ],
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
              monthly_gross_income_minor: 0,
              monthly_tax_minor: 0,
              monthly_net_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_allocated_investments_minor: 0,
              monthly_unallocated_cash_minor: 0,
              projected_monthly_savings_low_minor: 0,
              projected_monthly_savings_typical_minor: 0,
              projected_monthly_savings_high_minor: 0,
              savings_rate_typical_bps: 0,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            months: 6,
            fixed_monthly_minor: 0,
            everyday_monthly_minor: 0,
            sporadic_annual_minor: 0,
            categories: [],
            recurring_candidates: [],
            inferred_investment_flows: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/recurring')) {
        return new Response(JSON.stringify({ scope: 'household', inflows: [], outflows: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <CashflowModeler scope="household" onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const ytdCard = await screen.findByTestId('ytd-model-suggestions-card');
      expect(ytdCard).toHaveTextContent('Modeled from Uploaded YTD Summary');
      expect(ytdCard).toHaveTextContent('Base Salary');
      expect(ytdCard).toHaveTextContent('401(k) Pre-Tax');

      // Wait for CashflowModeler hydration guard (50ms) to arm auto-save
      await new Promise((r) => setTimeout(r, 100));

      // Clicking citation navigates to documents with focusDocumentId
      fireEvent.click(screen.getByTestId('ytd-source-citation-doc-ytd-1'));
      expect(useUiStore.getState().focusDocumentId).toBe('doc-ytd-1');
      expect(onNavigate).toHaveBeenCalledWith('documents');

      // Apply modeled values
      fireEvent.click(screen.getByTestId('apply-ytd-model-btn'));
      await screen.findByDisplayValue('Base Salary');

      // Editing the modeled income amount marks row as Overridden
      const grossInputs = screen.getAllByPlaceholderText('Gross $');
      fireEvent.change(grossInputs[0]!, { target: { value: '22000' } });
      expect(await screen.findByText('Overridden')).toBeInTheDocument();

      await waitFor(
        () => {
          expect(putBodies.length).toBeGreaterThan(0);
          const latest = putBodies[putBodies.length - 1]!;
          const streams = latest['income_streams'] as Array<Record<string, unknown>>;
          expect(streams[0]?.['is_overridden']).toBe(true);
          expect(streams[0]?.['source_document_id']).toBe('doc-ytd-1');
        },
        { timeout: 2000 },
      );
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.18.0: renders target_account_name badges and wires target_account_id and taxPctStr cleanly on Apply Modeled Values', async () => {
    const putBodies: Array<Record<string, unknown>> = [];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'PUT' && url.includes('/api/v1/cashflow/model')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        putBodies.push(body);
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: body['income_streams'] ?? [],
            fixed_expenses: body['fixed_expenses'] ?? [],
            everyday_expenses: body['everyday_expenses'] ?? {
              low_minor: 0,
              typical_minor: 0,
              high_minor: 0,
              categories: [],
            },
            sporadic_buckets: body['sporadic_buckets'] ?? [],
            investment_allocations: body['investment_allocations'] ?? [],
            summary: {
              monthly_income_minor: 1000000,
              monthly_gross_income_minor: 1500000,
              monthly_tax_minor: 500000,
              monthly_net_income_minor: 1000000,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_allocated_investments_minor: 350000,
              monthly_unallocated_cash_minor: 650000,
              projected_monthly_savings_low_minor: 1000000,
              projected_monthly_savings_typical_minor: 1000000,
              projected_monthly_savings_high_minor: 1000000,
              savings_rate_typical_bps: 10000,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/ytd-model-suggestions')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            tax_summary: {
              total_tax_minor: 5500000,
              effective_tax_bps: 3150,
              fed_withheld_minor: 3200000,
              ca_withheld_minor: 1500000,
            },
            income_items: [
              {
                name: 'Alex Rivera — Base Salary',
                cadence: 'monthly',
                monthly_amount_minor: 1500000,
                effective_tax_bps: 3150,
                ytd_total_minor: 16500000,
                elapsed_months: 11,
                source_document_id: 'doc-ukg-1',
                source_document_title: 'Synthetic UKG YTD Summary',
                basis_label: '11 mo YTD',
              },
            ],
            contribution_items: [
              {
                label: 'Alex Rivera — 401(k) Pre-Tax',
                source: 'payroll_pretax',
                monthly_amount_minor: 200000,
                target_account_id: 'acct-401k',
                target_account_name: 'Vanguard 401(k)',
                ytd_total_minor: 2200000,
                elapsed_months: 11,
                source_document_id: 'doc-ukg-1',
                source_document_title: 'Synthetic UKG YTD Summary',
                basis_label: '11 mo YTD',
              },
              {
                label: 'Alex Rivera — RSU / GSU Net Shares',
                source: 'payroll_rsu',
                monthly_amount_minor: 150000,
                target_account_id: 'acct-rsu',
                target_account_name: 'Schwab RSU',
                ytd_total_minor: 1650000,
                elapsed_months: 11,
                source_document_id: 'doc-ukg-1',
                source_document_title: 'Synthetic UKG YTD Summary',
                basis_label: '11 mo YTD',
              },
            ],
            sources: [
              {
                document_id: 'doc-ukg-1',
                title: 'Synthetic UKG YTD Summary',
                pay_date: '2026-11-28',
                tax_year: 2026,
                elapsed_months: 11,
              },
            ],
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
              monthly_gross_income_minor: 0,
              monthly_tax_minor: 0,
              monthly_net_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_allocated_investments_minor: 0,
              monthly_unallocated_cash_minor: 0,
              projected_monthly_savings_low_minor: 0,
              projected_monthly_savings_typical_minor: 0,
              projected_monthly_savings_high_minor: 0,
              savings_rate_typical_bps: 0,
            },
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
                id: 'acct-401k',
                institution_id: 'vanguard',
                name: 'Vanguard 401(k)',
                mask_last4: '4010',
                account_class: 'retirement',
                account_subtype: '401k',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'user-1',
                currency: 'USD',
                current_balance_minor: 10000000,
                attributed_balance_minor: 10000000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: '2026-11-28T00:00:00Z',
                is_stale: false,
                is_active: true,
              },
              {
                id: 'acct-rsu',
                institution_id: 'schwab',
                name: 'Schwab RSU',
                mask_last4: '9001',
                account_class: 'investment',
                account_subtype: 'brokerage',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'user-1',
                currency: 'USD',
                current_balance_minor: 5000000,
                attributed_balance_minor: 5000000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: '2026-11-28T00:00:00Z',
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            months: 6,
            fixed_monthly_minor: 0,
            everyday_monthly_minor: 0,
            sporadic_annual_minor: 0,
            categories: [],
            recurring_candidates: [],
            inferred_investment_flows: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/recurring')) {
        return new Response(JSON.stringify({ scope: 'household', inflows: [], outflows: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <CashflowModeler scope="household" />
        </QueryClientProvider>,
      );

      const ytdCard = await screen.findByTestId('ytd-model-suggestions-card');
      expect(ytdCard).toHaveTextContent('→ Vanguard 401(k)');
      expect(ytdCard).toHaveTextContent('→ Schwab RSU');

      // Wait for CashflowModeler hydration guard (50ms) to arm auto-save
      await new Promise((r) => setTimeout(r, 100));

      fireEvent.click(screen.getByTestId('apply-ytd-model-btn'));
      await screen.findByDisplayValue('Alex Rivera — Base Salary');

      const taxInput = screen.getByLabelText('Tax % for Alex Rivera — Base Salary') as HTMLInputElement;
      expect(taxInput.value).toBe('31.5');
      expect(taxInput.value).not.toContain('NaN');

      expect(await screen.findByDisplayValue('Vanguard 401(k)')).toBeInTheDocument();
      expect(await screen.findByDisplayValue('Schwab RSU')).toBeInTheDocument();

      await waitFor(
        () => {
          expect(putBodies.length).toBeGreaterThan(0);
          const latest = putBodies[putBodies.length - 1]!;
          const streams = latest['income_streams'] as Array<Record<string, unknown>>;
          const allocs = latest['investment_allocations'] as Array<Record<string, unknown>>;
          expect(streams[0]?.['effective_tax_bps']).toBe(3150);
          expect(allocs).toHaveLength(2);
          expect(allocs[0]?.['target_account_id']).toBe('acct-401k');
          expect(allocs[1]?.['target_account_id']).toBe('acct-rsu');
        },
        { timeout: 2000 },
      );
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.19.3: subtracts all employee-funded allocations from Unallocated Cash while keeping employer_match additive', async () => {
    useUiStore.setState({ privacyMode: false });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/ytd-model-suggestions')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_items: [],
            contribution_items: [],
            sources: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [
              {
                id: 'inc-1',
                name: 'Alex Rivera — Base Salary',
                cadence: 'monthly',
                amount_minor: 2000000,
                effective_tax_bps: 3000,
                is_pretax: false,
              },
            ],
            fixed_expenses: [
              {
                id: 'fix-1',
                name: 'Housing',
                category: 'Housing',
                monthly_amount_minor: 400000,
              },
            ],
            everyday_expenses: { low_minor: 0, typical_minor: 0, high_minor: 0, categories: [] },
            sporadic_buckets: [],
            investment_allocations: [
              {
                id: 'alloc-rsu',
                label: 'Schwab RSU Net',
                target_account_id: 'acct-rsu',
                monthly_amount_minor: 250000,
                source: 'payroll_rsu',
              },
              {
                id: 'alloc-pretax',
                label: '401(k) Pre-Tax',
                target_account_id: 'acct-401k',
                monthly_amount_minor: 200000,
                source: 'payroll_pretax',
              },
              {
                id: 'alloc-aftertax',
                label: '401(k) After-Tax',
                target_account_id: 'acct-401k',
                monthly_amount_minor: 150000,
                source: 'payroll_aftertax',
              },
              {
                id: 'alloc-surplus',
                label: 'Brokerage Auto-Invest',
                target_account_id: 'acct-rsu',
                monthly_amount_minor: 100000,
                source: 'post_tax_surplus',
              },
              {
                id: 'alloc-match',
                label: 'Employer Match',
                target_account_id: 'acct-401k',
                monthly_amount_minor: 50000,
                source: 'employer_match',
              },
            ],
            summary: {
              monthly_income_minor: 1400000,
              monthly_gross_income_minor: 2000000,
              monthly_tax_minor: 600000,
              monthly_net_income_minor: 1400000,
              monthly_fixed_minor: 400000,
              monthly_everyday_low_minor: 0,
              monthly_everyday_typical_minor: 0,
              monthly_everyday_high_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_allocated_investments_minor: 750000,
              monthly_unallocated_cash_minor: 300000,
              projected_monthly_savings_low_minor: 1000000,
              projected_monthly_savings_typical_minor: 1000000,
              projected_monthly_savings_high_minor: 1000000,
              savings_rate_typical_bps: 7143,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            months: 6,
            fixed_monthly_minor: 0,
            everyday_monthly_minor: 0,
            sporadic_annual_minor: 0,
            categories: [],
            recurring_candidates: [],
            inferred_investment_flows: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/recurring')) {
        return new Response(JSON.stringify({ scope: 'household', inflows: [], outflows: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <CashflowModeler scope="household" />
        </QueryClientProvider>,
      );

      // Net = $14,000, Expenses = $4,000 => Surplus = $10,000
      // Employee-funded = $2,500 + $2,000 + $1,500 + $1,000 = $7,000 => Unallocated = $3,000
      // Employer match = $500 (shown separately from Employee Invested)
      await waitFor(() => {
        expect(screen.getByTestId('invested-total-value')).toHaveTextContent('$7,000');
      });
      expect(screen.getByTestId('cashflow-waterfall-strip')).toHaveTextContent('+ Employer Match $500');
      expect(screen.getByTestId('unallocated-cash-value')).toHaveTextContent('$3,000');
      expect(screen.getByTestId('investment-allocations-card')).toHaveTextContent(
        'Employee-Funded Allocated: $7,000 / $10,000',
      );
      expect(screen.getByTestId('investment-allocations-card')).toHaveTextContent('70%');

      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(screen.getByTestId('invested-total-value')).toHaveTextContent('$•••,•••');
      expect(screen.getByTestId('unallocated-cash-value')).toHaveTextContent('$•••,•••');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
