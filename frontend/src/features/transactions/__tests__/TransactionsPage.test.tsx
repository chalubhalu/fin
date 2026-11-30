import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TransactionsPage } from '../TransactionsPage';

describe('v2.11.1/v2.11.2 TransactionsPage Category Filter', () => {
  it('filters by specific category, Uncategorized, and resets via Clear filters', async () => {
    const requestedUrls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      requestedUrls.push(url);
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-1',
                name: 'Checking',
                institution_id: 'chase',
                account_class: 'depository',
                account_subtype: 'checking',
                currency: 'USD',
                current_balance_minor: 500000,
                is_liability: false,
                visibility: 'household',
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-food', name: 'Groceries', group_type: 'expense', color: '#10B981' },
              { id: 'cat-travel', name: 'Travel', group_type: 'expense', color: '#3B82F6' },
            ],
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
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <TransactionsPage />
        </QueryClientProvider>,
      );

      const catSelect = await screen.findByTestId('tx-category-filter');
      await screen.findByRole('option', { name: 'Groceries' });

      fireEvent.change(catSelect, { target: { value: 'cat-food' } });
      await waitFor(() => {
        expect(requestedUrls.some((u) => u.includes('category_id=cat-food'))).toBe(true);
      });

      fireEvent.change(catSelect, { target: { value: '__uncategorized__' } });
      await waitFor(() => {
        expect(requestedUrls.some((u) => u.includes('category_ids=__uncategorized__'))).toBe(true);
      });

      const clearBtn = screen.getByRole('button', { name: 'Clear filters' });
      fireEvent.click(clearBtn);
      expect((catSelect as HTMLSelectElement).value).toBe('');
      expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('shows Set up as rule prompt after category edit, runs live dry-run preview, and saves & applies rule', async () => {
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
      if (method === 'PATCH' && url.includes('/api/v1/transactions/tx-1')) {
        return new Response(JSON.stringify({ id: 'tx-1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules/preview')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        postCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            matched_count: 4,
            would_update_count: 3,
            already_matching_count: 1,
            sample_matches: [
              {
                id: 'tx-2',
                posted_date: '2026-11-10',
                merchant: 'WHOLE FOODS #102',
                description: 'WHOLE FOODS #102',
                amount_minor: -8450,
                current_category_name: 'Uncategorized',
                new_category_name: 'Groceries',
                will_change: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        postCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            id: 'rule-new-1',
            name: 'WHOLE FOODS → Groceries',
            priority: 100,
            match_field: 'merchant',
            match_operator: 'contains',
            match_value: 'WHOLE FOODS',
            assign_category_id: 'cat-food',
            assign_merchant_name: null,
            mark_as_transfer: false,
            is_active: true,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules/apply')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        postCalls.push({ url, body });
        return new Response(
          JSON.stringify({ matched_count: 4, updated_count: 3, dry_run: false }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-food', name: 'Groceries', group_type: 'expense', color: '#10B981' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/rules')) {
        return new Response(JSON.stringify({ rules: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: 'tx-1',
                account_id: 'acc-1',
                account_name: 'Checking',
                posted_date: '2026-11-15',
                amount_minor: -5000,
                currency: 'USD',
                status: 'posted',
                merchant_raw: 'WHOLE FOODS #101',
                merchant_normalized: 'WHOLE FOODS',
                description_raw: 'WHOLE FOODS #101',
                category_id: null,
                is_internal_transfer: false,
                is_excluded_from_cashflow: false,
                is_reviewed: false,
                notes: null,
              },
            ],
            total: 1,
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
          <TransactionsPage />
        </QueryClientProvider>,
      );

      const rowCatSelect = await screen.findByLabelText('Category');
      await within(rowCatSelect).findByRole('option', { name: 'Groceries' });
      fireEvent.change(rowCatSelect, { target: { value: 'cat-food' } });

      const setupBtn = await screen.findByTestId('tx-setup-rule-prompt-btn');
      fireEvent.click(setupBtn);

      const summary = await screen.findByTestId('rule-dry-run-summary');
      expect(summary).toHaveTextContent('Dry Run: 4 matched · 3 would be updated');
      expect(screen.getByText('WHOLE FOODS #102')).toBeInTheDocument();

      const saveApplyBtn = screen.getByRole('button', {
        name: 'Save & Apply to 3 Transactions',
      });
      fireEvent.click(saveApplyBtn);

      await waitFor(() => {
        expect(postCalls.some((c) => c.url.endsWith('/api/v1/rules'))).toBe(true);
        expect(postCalls.some((c) => c.url.endsWith('/api/v1/rules/apply'))).toBe(true);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.13.0: sends account_id and 2nd AND filter to /api/v1/rules/preview and /api/v1/rules', async () => {
    const postCalls: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules/preview')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        postCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            matched_count: 2,
            would_update_count: 2,
            already_matching_count: 0,
            sample_matches: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        postCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            id: 'rule-combo-1',
            name: String(body['name'] ?? 'Combo Rule'),
            priority: 100,
            match_field: 'merchant',
            match_operator: 'contains',
            match_value: 'WHOLEFDS',
            account_id: 'acc-1',
            match_combinator: 'AND',
            match_field_2: 'description',
            match_operator_2: 'contains',
            match_value_2: 'AUSTIN',
            amount_direction: 'outflow',
            assign_category_id: 'cat-food',
            assign_merchant_name: null,
            mark_as_transfer: false,
            is_active: true,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.endsWith('/api/v1/rules/apply')) {
        return new Response(
          JSON.stringify({ matched_count: 2, updated_count: 2, dry_run: false }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-1',
                name: 'Checking',
                institution_id: 'chase',
                mask_last4: '1234',
                account_class: 'depository',
                account_subtype: 'checking',
                currency: 'USD',
                current_balance_minor: 500000,
                attributed_balance_minor: 500000,
                split_bps: 10000,
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'user-1',
                sync_health: 'healthy',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-food', name: 'Groceries', group_type: 'expense', color: '#10B981' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/rules')) {
        return new Response(JSON.stringify({ rules: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(JSON.stringify({ items: [], total: 0 }), {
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
          <TransactionsPage />
        </QueryClientProvider>,
      );

      const rulesBtn = await screen.findByRole('button', { name: /Rules/i });
      fireEvent.click(rulesBtn);

      const accountSelect = await screen.findByTestId('rule-account-select');
      await within(accountSelect).findByRole('option', { name: 'Checking (••1234)' });
      fireEvent.change(accountSelect, { target: { value: 'acc-1' } });

      const directionSelect = screen.getByTestId('rule-direction-select');
      fireEvent.change(directionSelect, { target: { value: 'outflow' } });

      fireEvent.change(screen.getByPlaceholderText('Rule Name (e.g. Whole Foods)'), {
        target: { value: 'Checking Whole Foods' },
      });
      fireEvent.change(screen.getByPlaceholderText('Match pattern (e.g. WHOLEFDS)'), {
        target: { value: 'WHOLEFDS' },
      });

      const modal = screen.getByRole('button', { name: 'Save Rule' }).closest('form')!;
      const catSelect = within(modal).getAllByRole('combobox')[0]!;
      fireEvent.change(catSelect, { target: { value: 'cat-food' } });

      fireEvent.click(screen.getByRole('button', { name: /\+ Combine with 2nd filter/i }));
      fireEvent.change(screen.getByTestId('rule-combinator-select'), { target: { value: 'AND' } });
      fireEvent.change(screen.getByTestId('rule-field2-select'), { target: { value: 'description' } });
      fireEvent.change(screen.getByTestId('rule-value2-input'), { target: { value: 'AUSTIN' } });

      await waitFor(() => {
        const previewCall = [...postCalls]
          .reverse()
          .find((c) => c.url.endsWith('/api/v1/rules/preview'));
        expect(previewCall).toBeDefined();
        expect(previewCall?.body).toMatchObject({
          account_id: 'acc-1',
          amount_direction: 'outflow',
          match_combinator: 'AND',
          match_field_2: 'description',
          match_value_2: 'AUSTIN',
        });
      });

      fireEvent.click(screen.getByRole('button', { name: /Save & Apply to 2 Transactions/i }));

      await waitFor(() => {
        const createCall = postCalls.find((c) => c.url.endsWith('/api/v1/rules'));
        expect(createCall).toBeDefined();
        expect(createCall?.body).toMatchObject({
          name: 'Checking Whole Foods',
          account_id: 'acc-1',
          amount_direction: 'outflow',
          match_combinator: 'AND',
          match_field_2: 'description',
          match_operator_2: 'contains',
          match_value_2: 'AUSTIN',
        });
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
