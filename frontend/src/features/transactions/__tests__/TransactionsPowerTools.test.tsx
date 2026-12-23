import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TransactionsPage } from '../TransactionsPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v3.1.0 Transactions Power-Tools, MerchantBadge & Visual IF/THEN Rules', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false });
  });

  it('renders offline MerchantBadges, multi-select bulk bar, Split Transaction modal guard, and Unsplit', async () => {
    useUiStore.setState({ privacyMode: true });
    const apiCalls: Array<{ method: string; url: string; body?: unknown }> = [];

    let txList = [
      {
        id: 'tx-parent-1',
        account_id: 'acc-1',
        account_name: 'Chase Checking',
        mask_last4: '4102',
        institution_id: 'chase',
        posted_date: '2026-11-20',
        amount_minor: -10000,
        currency: 'USD',
        status: 'posted',
        merchant_raw: 'COSTCO WHSE #101',
        merchant_normalized: 'Costco Wholesale',
        description_raw: 'COSTCO WHSE #101',
        category_id: 'cat-food',
        category_name: 'Groceries',
        is_internal_transfer: false,
        is_excluded_from_cashflow: false,
        is_reviewed: false,
        notes: null,
        parent_transaction_id: null,
        tags: ['bulk'],
      },
      {
        id: 'tx-child-1',
        account_id: 'acc-1',
        account_name: 'Chase Checking',
        mask_last4: '4102',
        institution_id: 'chase',
        posted_date: '2026-11-19',
        amount_minor: -4500,
        currency: 'USD',
        status: 'posted',
        merchant_raw: 'TARGET #22',
        merchant_normalized: 'Target',
        description_raw: 'TARGET #22',
        category_id: 'cat-food',
        category_name: 'Groceries',
        is_internal_transfer: false,
        is_excluded_from_cashflow: false,
        is_reviewed: false,
        notes: null,
        parent_transaction_id: 'tx-orig-parent',
        tags: [],
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      apiCalls.push({ method, url, body });

      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'csrf-1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/categories') && method === 'GET') {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-food', name: 'Groceries', group_type: 'expense', color: '#10B981' },
              { id: 'cat-home', name: 'Household', group_type: 'expense', color: '#3B82F6' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.endsWith('/api/v1/transactions/bulk')) {
        return new Response(JSON.stringify({ updated_count: 1 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.includes('/api/v1/transactions/tx-parent-1/split')) {
        return new Response(
          JSON.stringify({
            parent_id: 'tx-parent-1',
            splits: [
              { ...txList[0]!, id: 'tx-s1', parent_transaction_id: 'tx-parent-1', amount_minor: -6000 },
              { ...txList[0]!, id: 'tx-s2', parent_transaction_id: 'tx-parent-1', amount_minor: -4000 },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'DELETE' && url.includes('/api/v1/transactions/tx-child-1/split')) {
        txList = txList.filter((t) => t.id !== 'tx-child-1');
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(JSON.stringify({ items: txList, total: txList.length }), {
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

      // Offline MerchantBadges (zero external image requests)
      const badges = await screen.findAllByTestId('merchant-badge');
      expect(badges[0]).toHaveAttribute('data-merchant-badge-abbr', 'CO');
      expect(badges[1]).toHaveAttribute('data-merchant-badge-abbr', 'TG');
      expect(badges.every((b) => b.querySelectorAll('img').length === 0)).toBe(true);
      expect(
        Array.from(document.querySelectorAll('img')).every(
          (img) => !/^https?:\/\//i.test(img.getAttribute('src') ?? ''),
        ),
      ).toBe(true);

      // Inline tag chip visible
      expect(screen.getByTestId('tx-tag-tx-parent-1-bulk')).toHaveTextContent('#bulk');

      // Multi-select + Sticky Bulk Action Bar
      fireEvent.click(screen.getByTestId('tx-select-tx-parent-1'));
      expect(screen.getByTestId('tx-bulk-bar')).toBeInTheDocument();
      fireEvent.change(screen.getByTestId('bulk-tag-input'), { target: { value: 'costco-run' } });
      fireEvent.click(screen.getByTestId('bulk-add-tag-btn'));
      await waitFor(() => {
        expect(
          apiCalls.some(
            (c) =>
              c.url.endsWith('/api/v1/transactions/bulk') &&
              JSON.stringify(c.body).includes('costco-run'),
          ),
        ).toBe(true);
      });

      // Open Split Modal on tx-parent-1
      fireEvent.click(screen.getByTestId('tx-split-btn-tx-parent-1'));
      expect(screen.getByTestId('split-tx-modal')).toBeInTheDocument();

      // CurrencyInput inside split modal respects privacyMode masking
      const splitInput0 = screen.getByTestId('split-amount-input-0') as HTMLInputElement;
      expect(splitInput0.type).toBe('password');
      expect(splitInput0.getAttribute('data-privacy-masked')).toBe('true');

      // Live remaining-balance guard disables submit on penny mismatch
      fireEvent.change(splitInput0, { target: { value: '60.01' } });
      expect(screen.getByTestId('confirm-split-btn')).toBeDisabled();

      // Exact penny balance enables Confirm Split
      fireEvent.change(splitInput0, { target: { value: '60' } });
      fireEvent.change(screen.getByTestId('split-amount-input-1'), { target: { value: '40' } });
      const confirmBtn = screen.getByTestId('confirm-split-btn');
      expect(confirmBtn).not.toBeDisabled();
      fireEvent.click(confirmBtn);

      await waitFor(() => {
        const splitCall = apiCalls.find((c) => c.url.includes('/tx-parent-1/split'));
        expect(splitCall).toBeDefined();
        expect(splitCall?.body).toEqual({
          splits: [
            { amount_minor: -6000, category_id: 'cat-food', notes: null },
            { amount_minor: -4000, category_id: null, notes: null },
          ],
        });
      });

      // Unsplit button on split child row
      fireEvent.click(screen.getByTestId('tx-unsplit-btn-tx-child-1'));
      await waitFor(() => {
        expect(
          apiCalls.some(
            (c) => c.method === 'DELETE' && c.url.includes('/api/v1/transactions/tx-child-1/split'),
          ),
        ).toBe(true);
      });
    } finally {
      qc.clear();
    }
  });

  it('supports Visual IF/THEN rule reorder, stop_processing toggle, and Category Manager CRUD', async () => {
    const apiCalls: Array<{ method: string; url: string; body?: unknown }> = [];
    const rules = [
      {
        id: 'r-1',
        name: 'Rule Alpha',
        priority: 10,
        match_field: 'merchant',
        match_operator: 'contains',
        match_value: 'COSTCO',
        assign_category_id: 'cat-food',
        assign_merchant_name: null,
        mark_as_transfer: false,
        is_active: true,
        stop_processing: true,
      },
      {
        id: 'r-2',
        name: 'Rule Beta',
        priority: 20,
        match_field: 'description',
        match_operator: 'contains',
        match_value: 'UBER',
        assign_category_id: 'cat-home',
        assign_merchant_name: null,
        mark_as_transfer: false,
        is_active: true,
        stop_processing: false,
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      apiCalls.push({ method, url, body });

      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'csrf-1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/categories') && method === 'POST') {
        return new Response(
          JSON.stringify({ id: 'cat-pets', name: 'Pets', group_type: 'expense', color: '#10B981' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-food', name: 'Groceries', group_type: 'expense', color: '#10B981' },
              { id: 'cat-home', name: 'Household', group_type: 'expense', color: '#3B82F6' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/rules') && method === 'GET') {
        return new Response(JSON.stringify({ rules }), {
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

      // Category Manager modal
      fireEvent.click(screen.getByTestId('open-categories-btn'));
      expect(screen.getByTestId('manage-categories-modal')).toBeInTheDocument();
      fireEvent.change(screen.getByTestId('new-category-name-input'), { target: { value: 'Pets' } });
      fireEvent.click(screen.getByTestId('create-category-btn'));
      await waitFor(() => {
        expect(
          apiCalls.some((c) => c.method === 'POST' && c.url.endsWith('/api/v1/categories')),
        ).toBe(true);
      });
      fireEvent.click(screen.getByLabelText('Close categories modal'));

      // Visual IF/THEN Rules modal
      fireEvent.click(screen.getByTestId('open-rules-btn'));
      await screen.findByTestId('rule-card-r-1');

      // Reorder Rule Beta up
      fireEvent.click(screen.getByTestId('rule-move-up-r-2'));
      await waitFor(() => {
        const reorderCall = apiCalls.find((c) => c.url.endsWith('/api/v1/rules/reorder'));
        expect(reorderCall?.body).toEqual({ rule_ids: ['r-2', 'r-1'] });
      });

      // Toggle stop_processing on Rule Alpha
      fireEvent.click(screen.getByTestId('rule-stop-toggle-r-1'));
      await waitFor(() => {
        const patchCall = apiCalls.find(
          (c) => c.method === 'PATCH' && c.url.endsWith('/api/v1/rules/r-1'),
        );
        expect(patchCall?.body).toEqual({ stop_processing: false });
      });
    } finally {
      qc.clear();
    }
  });

  it('v3.2.0: attaches & unlinks receipts and runs Smart Bayes Suggest + Auto-Categorize', async () => {
    const requests: Array<{ method: string; url: string }> = [];
    let txRows = [
      {
        id: 'tx-bayes-1',
        account_id: 'acc-1',
        account_name: 'Chase Checking',
        mask_last4: '4102',
        institution_id: 'chase',
        posted_date: '2026-11-22',
        amount_minor: -6420,
        currency: 'USD',
        status: 'posted',
        merchant_raw: 'WHOLE FOODS #109',
        merchant_normalized: 'Whole Foods',
        description_raw: 'WHOLE FOODS MARKET',
        category_id: null as string | null,
        category_name: null as string | null,
        is_internal_transfer: false,
        is_excluded_from_cashflow: false,
        is_reviewed: false,
        notes: null,
        parent_transaction_id: null,
        tags: [],
        receipt_document_id: null as string | null,
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      requests.push({ method, url });

      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'csrf-1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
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
      if (method === 'POST' && url.includes('/api/v1/transactions/tx-bayes-1/receipt')) {
        txRows = txRows.map((t) =>
          t.id === 'tx-bayes-1' ? { ...t, receipt_document_id: 'doc-rcpt-1' } : t,
        );
        return new Response(
          JSON.stringify({ transaction_id: 'tx-bayes-1', receipt_document_id: 'doc-rcpt-1' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'DELETE' && url.includes('/api/v1/transactions/tx-bayes-1/receipt')) {
        txRows = txRows.map((t) =>
          t.id === 'tx-bayes-1' ? { ...t, receipt_document_id: null } : t,
        );
        return new Response(
          JSON.stringify({ transaction_id: 'tx-bayes-1', receipt_document_id: null }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/transactions/suggest-categories')) {
        return new Response(
          JSON.stringify({
            suggestions: [
              {
                transaction_id: 'tx-bayes-1',
                suggested_category_id: 'cat-food',
                suggested_category_name: 'Groceries',
                confidence_bps: 9200,
                matched_tokens: ['whole', 'foods'],
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (method === 'POST' && url.includes('/api/v1/transactions/auto-categorize')) {
        txRows = txRows.map((t) =>
          t.id === 'tx-bayes-1'
            ? { ...t, category_id: 'cat-food', category_name: 'Groceries' }
            : t,
        );
        return new Response(JSON.stringify({ updated_count: 1 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(JSON.stringify({ items: txRows, total: txRows.length }), {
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

      // Attach receipt file
      const fileInput = await screen.findByTestId('tx-receipt-input-tx-bayes-1');
      const file = new File(['%PDF-1.4'], 'whole-foods-receipt.pdf', { type: 'application/pdf' });
      fireEvent.change(fileInput, { target: { files: [file] } });

      const receiptPill = await screen.findByTestId('tx-receipt-pill-tx-bayes-1');
      expect(receiptPill).toHaveAttribute('href', '/api/v1/documents/doc-rcpt-1/content');

      // Unlink receipt
      fireEvent.click(screen.getByTestId('tx-receipt-unlink-tx-bayes-1'));
      await waitFor(() => {
        expect(screen.queryByTestId('tx-receipt-pill-tx-bayes-1')).toBeNull();
      });

      // Date-grouped Monarch-style feed with zero <table> markup
      expect(screen.getByTestId('tx-feed')).toBeInTheDocument();
      expect(screen.getByTestId('tx-row-tx-bayes-1')).toBeInTheDocument();
      expect(document.querySelector('table')).toBeNull();

      // Smart Suggest (no Bayes jargon)
      const suggestBtn = screen.getByTestId('bayes-suggest-btn');
      expect(suggestBtn).toHaveTextContent('Smart Suggest');
      expect(suggestBtn).not.toHaveTextContent(/Bayes/i);
      fireEvent.click(suggestBtn);
      const sugRow = await screen.findByTestId('bayes-suggestion-tx-bayes-1');
      expect(sugRow).toHaveTextContent('92% confidence');
      expect(sugRow).toHaveTextContent('Groceries');

      fireEvent.click(screen.getByTestId('bayes-auto-apply-btn'));
      await waitFor(() => {
        expect(
          requests.some(
            (r) => r.method === 'POST' && r.url.endsWith('/api/v1/transactions/auto-categorize'),
          ),
        ).toBe(true);
      });
    } finally {
      qc.clear();
    }
  });
});
